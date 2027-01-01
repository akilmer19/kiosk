#!/usr/bin/env python3
"""
Kiosk — feed fetcher
--------------------
Reads connectors.json (the source catalog) and writes feed.json, which the
static frontend (index.html) reads. Runs in GitHub Actions on a cron.

Each connector in connectors.json declares how it's sourced:
  - {"type": "nyt"}                       -> NYT Top Stories API (if NYT_API_KEY
                                             is set) else NYT public RSS.
  - {"type": "gnews", "domain": "x.com"}  -> Google News section-scoped RSS
                                             (site:x.com + topic terms).

All sourcing is sanctioned: headlines, summaries, and links only — never
article bodies or paywalled content. Readers click through to each outlet.

Add a source by adding one line to connectors.json; both this script and the
frontend pick it up automatically (the frontend fetches connectors.json too).
"""

import os, re, sys, json, time, html, calendar, datetime as dt
from urllib.parse import quote
import requests, feedparser

UA = "KioskFeedBot/1.0 (+https://github.com/; personal news reader)"
TIMEOUT = 20
PER_FEED = 6          # max items kept per (connector, topic)
TOTAL_CAP = 300       # max items in feed.json
WINDOW_DAYS = 4       # how far back to keep anything

NYT_KEY = os.environ.get("NYT_API_KEY", "").strip()

# NYT Top Stories API sections / public-RSS sections, keyed by our topic.
NYT_API_SECTIONS = {"breaking": "home", "business": "business", "politics": "politics",
                    "tech": "technology", "sports": "sports", "food": "food",
                    "art": "arts", "travel": "travel"}
NYT_RSS_SECTIONS = {"breaking": "HomePage", "business": "Business", "politics": "Politics",
                    "tech": "Technology", "sports": "Sports", "food": "DiningandWine",
                    "art": "Arts", "travel": "Travel"}

# English query terms, keyed by topic id — filled from topics.json in main().
TOPIC_TERMS_EN = {}
# French overrides for French-language sources.
TOPIC_TERMS_FR = {
    "art": "art OR culture OR exposition OR photographie",
    "travel": "voyage OR voyages OR destination",
}

TAG_RE = re.compile(r"<[^>]+>")

def clean_text(s):
    if not s:
        return ""
    return re.sub(r"\s+", " ", html.unescape(TAG_RE.sub("", s))).strip()

def strip_source_suffix(title):
    # Google News appends " - Outlet Name"; drop it.
    return re.sub(r"\s*[-\u2013|]\s*[^-\u2013|]{2,40}$", "", title).strip()

def to_iso(entry):
    for key in ("published_parsed", "updated_parsed"):
        t = entry.get(key)
        if t:
            return dt.datetime.utcfromtimestamp(calendar.timegm(t)).replace(tzinfo=dt.timezone.utc).isoformat()
    return None

def gnews_url(domain, topic, lang):
    if lang == "fr":
        terms = TOPIC_TERMS_FR.get(topic, TOPIC_TERMS_EN.get(topic, ""))
    else:
        terms = TOPIC_TERMS_EN.get(topic, "")
    q = f"{terms} site:{domain} when:{WINDOW_DAYS}d".strip()
    edition = "hl=fr&gl=FR&ceid=FR:fr" if lang == "fr" else "hl=en-US&gl=US&ceid=US:en"
    return f"https://news.google.com/rss/search?q={quote(q)}&{edition}"

def fetch(url):
    r = requests.get(url, headers={"User-Agent": UA}, timeout=TIMEOUT)
    r.raise_for_status()
    return r.content

def add_rss(items, seen, outlet, topic, url, strip_suffix=True):
    try:
        feed = feedparser.parse(fetch(url))
    except Exception as e:
        print(f"  ! {outlet}/{topic}: {e}", file=sys.stderr)
        return 0
    kept = 0
    for e in feed.entries[:PER_FEED * 3]:
        link, title = (e.get("link") or "").strip(), clean_text(e.get("title"))
        if not link or not title:
            continue
        key = re.sub(r"[?#].*$", "", link)
        if key in seen:
            continue
        seen.add(key)
        items.append({
            "outlet": outlet, "topic": topic,
            "headline": strip_source_suffix(title) if strip_suffix else title,
            "dek": clean_text(e.get("summary"))[:240],
            "url": link,
            "published": to_iso(e) or dt.datetime.now(dt.timezone.utc).isoformat(),
        })
        kept += 1
        if kept >= PER_FEED:
            break
    print(f"  + {outlet}/{topic}: {kept}")
    return kept

def add_nyt(items, seen, topics):
    if NYT_KEY:
        for topic in topics:
            section = NYT_API_SECTIONS.get(topic)
            if not section:
                continue
            try:
                data = json.loads(fetch(f"https://api.nytimes.com/svc/topstories/v2/{section}.json?api-key={NYT_KEY}"))
            except Exception as e:
                print(f"  ! nyt/{topic} (api): {e}", file=sys.stderr)
                continue
            kept = 0
            for r in data.get("results", []):
                link, title = (r.get("url") or "").strip(), clean_text(r.get("title"))
                if not link or not title or link in seen:
                    continue
                seen.add(link)
                items.append({"outlet": "nyt", "topic": topic, "headline": title,
                              "dek": clean_text(r.get("abstract"))[:240], "url": link,
                              "published": r.get("published_date") or dt.datetime.now(dt.timezone.utc).isoformat()})
                kept += 1
                if kept >= PER_FEED:
                    break
            print(f"  + nyt/{topic} (api): {kept}")
            time.sleep(1)
    else:
        print("  (no NYT_API_KEY — using public RSS)")
        for topic in topics:
            section = NYT_RSS_SECTIONS.get(topic)
            if section:
                add_rss(items, seen, "nyt", topic,
                        f"https://rss.nytimes.com/services/xml/rss/nyt/{section}.xml", strip_suffix=False)

def main():
    with open("connectors.json", encoding="utf-8") as f:
        connectors = json.load(f)
    with open("topics.json", encoding="utf-8") as f:
        TOPIC_TERMS_EN.update({t["id"]: t.get("terms", "") for t in json.load(f)})

    items, seen = [], set()
    for c in connectors:
        cid, src = c["id"], c.get("source", {})
        print(f"{cid}:")
        if src.get("type") == "nyt":
            add_nyt(items, seen, c.get("topics", []))
        elif src.get("type") == "gnews":
            for topic in c.get("topics", []):
                add_rss(items, seen, cid, topic, gnews_url(src["domain"], topic, c.get("lang", "en")))
                time.sleep(0.4)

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
    print(f"\nWrote feed.json — {len(items)} articles from {len(connectors)} connectors.")

if __name__ == "__main__":
    main()
