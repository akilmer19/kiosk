#!/usr/bin/env python3
"""
Kiosk — feed fetcher
------------------------
Pulls recent articles across the configured outlets/topics and writes feed.json,
which the static frontend (index.html) reads. Runs in GitHub Actions on a cron.

Sourcing strategy (all sanctioned, headline + summary + link only):
  - NYT  : Top Stories API when NYT_API_KEY is set (richer), else NYT public RSS.
  - Others: Google News section-scoped RSS (site:<domain> + topic terms).
           This is robust to each outlet's own feed URLs changing, and every
           link resolves to the article on the outlet's own site.

Nothing here scrapes article bodies or touches paywalled content. Readers click
through and read the full piece on each outlet's site, logged in where needed.
"""

import os, re, sys, json, time, html, calendar, datetime as dt
from urllib.parse import quote
import requests, feedparser

UA = "KioskFeedBot/1.0 (+https://github.com/; personal news reader)"
TIMEOUT = 20
PER_FEED = 6          # max items kept per (outlet, topic)
TOTAL_CAP = 240       # max items in feed.json
WINDOW_DAYS = 4       # how far back to keep anything

NYT_KEY = os.environ.get("NYT_API_KEY", "").strip()

# ----------------------------------------------------------------------
# Config
# ----------------------------------------------------------------------
# Topics this app knows about (must match index.html).
TOPICS = ["breaking", "business", "sports", "food", "art", "travel"]

# NYT Top Stories API sections, keyed by our topic.
NYT_API_SECTIONS = {
    "breaking": "home", "business": "business", "sports": "sports",
    "food": "food", "art": "arts", "travel": "travel",
}
# NYT public-RSS sections (fallback when no API key).
NYT_RSS_SECTIONS = {
    "breaking": "HomePage", "business": "Business", "sports": "Sports",
    "food": "DiningandWine", "art": "Arts", "travel": "Travel",
}

# Non-NYT outlets: domain + which topics to pull + Google News edition language.
OUTLETS = {
    "wsj":    {"domain": "wsj.com",          "topics": ["breaking", "business"],                         "lang": "en"},
    "lat":    {"domain": "latimes.com",      "topics": ["breaking", "business", "sports", "art", "travel"],"lang": "en"},
    "sfc":    {"domain": "sfchronicle.com",  "topics": ["breaking", "food", "sports", "travel"],          "lang": "en"},
    "sfgate": {"domain": "sfgate.com",       "topics": ["breaking", "food", "travel"],                    "lang": "en"},
    "globe":  {"domain": "bostonglobe.com",  "topics": ["breaking", "sports", "food"],                    "lang": "en"},
    "buff":   {"domain": "buffalonews.com",  "topics": ["breaking", "sports"],                            "lang": "en"},
    "pm":     {"domain": "parismatch.com",   "topics": ["art", "travel"],                                 "lang": "fr"},
    "ap":     {"domain": "apnews.com",       "topics": ["breaking", "business", "sports"],                "lang": "en"},
    "npr":    {"domain": "npr.org",          "topics": ["breaking", "business", "sports"],                "lang": "en"},
}

TOPIC_TERMS = {
    "en": {
        "breaking": "",
        "business": "business OR economy OR markets",
        "sports":   "sports",
        "food":     "food OR dining OR restaurant OR recipe",
        "art":      "art OR museum OR exhibition OR gallery",
        "travel":   "travel OR destination",
    },
    "fr": {
        "art":    "art OR culture OR exposition OR photographie",
        "travel": "voyage OR voyages OR destination",
    },
}

# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
TAG_RE = re.compile(r"<[^>]+>")

def clean_text(s):
    if not s:
        return ""
    s = TAG_RE.sub("", s)
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()

def strip_source_suffix(title, outlet_label):
    # Google News appends " - Outlet Name"; drop it.
    return re.sub(r"\s*[-\u2013|]\s*[^-\u2013|]{2,40}$", "", title).strip() if " - " in title or " \u2013 " in title else title

def to_iso(entry):
    for key in ("published_parsed", "updated_parsed"):
        t = entry.get(key)
        if t:
            return dt.datetime.utcfromtimestamp(calendar.timegm(t)).replace(tzinfo=dt.timezone.utc).isoformat()
    return None

def gnews_url(domain, topic, lang):
    terms = TOPIC_TERMS.get(lang, {}).get(topic, TOPIC_TERMS["en"].get(topic, ""))
    q = f"{terms} site:{domain} when:{WINDOW_DAYS}d".strip()
    edition = "hl=fr&gl=FR&ceid=FR:fr" if lang == "fr" else "hl=en-US&gl=US&ceid=US:en"
    return f"https://news.google.com/rss/search?q={quote(q)}&{edition}"

def fetch(url):
    r = requests.get(url, headers={"User-Agent": UA}, timeout=TIMEOUT)
    r.raise_for_status()
    return r.content

def add_rss(items, seen, outlet, topic, url):
    try:
        feed = feedparser.parse(fetch(url))
    except Exception as e:
        print(f"  ! {outlet}/{topic}: {e}", file=sys.stderr)
        return 0
    kept = 0
    for e in feed.entries[:PER_FEED * 3]:
        link = (e.get("link") or "").strip()
        title = clean_text(e.get("title"))
        if not link or not title:
            continue
        key = re.sub(r"[?#].*$", "", link)
        if key in seen:
            continue
        seen.add(key)
        items.append({
            "outlet": outlet, "topic": topic,
            "headline": strip_source_suffix(title, outlet),
            "dek": clean_text(e.get("summary"))[:240],
            "url": link,
            "published": to_iso(e) or dt.datetime.now(dt.timezone.utc).isoformat(),
        })
        kept += 1
        if kept >= PER_FEED:
            break
    print(f"  + {outlet}/{topic}: {kept}")
    return kept

def add_nyt_api(items, seen):
    total = 0
    for topic, section in NYT_API_SECTIONS.items():
        url = f"https://api.nytimes.com/svc/topstories/v2/{section}.json?api-key={NYT_KEY}"
        try:
            data = json.loads(fetch(url))
        except Exception as e:
            print(f"  ! nyt/{topic} (api): {e}", file=sys.stderr)
            continue
        kept = 0
        for r in data.get("results", []):
            link = (r.get("url") or "").strip()
            title = clean_text(r.get("title"))
            if not link or not title or link in seen:
                continue
            seen.add(link)
            items.append({
                "outlet": "nyt", "topic": topic,
                "headline": title, "dek": clean_text(r.get("abstract"))[:240],
                "url": link, "published": r.get("published_date") or dt.datetime.now(dt.timezone.utc).isoformat(),
            })
            kept += 1
            if kept >= PER_FEED:
                break
        total += kept
        print(f"  + nyt/{topic} (api): {kept}")
        time.sleep(1)  # be gentle with the API rate limit
    return total

# ----------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------
def main():
    items, seen = [], set()

    print("NYT:")
    if NYT_KEY:
        add_nyt_api(items, seen)
    else:
        print("  (no NYT_API_KEY — using public RSS)")
        for topic, section in NYT_RSS_SECTIONS.items():
            add_rss(items, seen, "nyt", topic,
                    f"https://rss.nytimes.com/services/xml/rss/nyt/{section}.xml")

    for outlet, cfg in OUTLETS.items():
        print(f"{outlet}:")
        for topic in cfg["topics"]:
            add_rss(items, seen, outlet, topic, gnews_url(cfg["domain"], topic, cfg["lang"]))
            time.sleep(0.5)

    # Drop anything older than the window, sort newest first, cap.
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=WINDOW_DAYS)
    def parsed(a):
        try:
            return dt.datetime.fromisoformat(a["published"].replace("Z", "+00:00"))
        except Exception:
            return dt.datetime.now(dt.timezone.utc)
    items = [a for a in items if parsed(a) >= cutoff]
    items.sort(key=parsed, reverse=True)
    items = items[:TOTAL_CAP]

    out = {"generated": dt.datetime.now(dt.timezone.utc).isoformat(), "count": len(items), "articles": items}
    with open("feed.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"\nWrote feed.json — {len(items)} articles.")

if __name__ == "__main__":
    main()
