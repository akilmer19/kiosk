# Kiosk

A personal news reader that pulls headlines from your outlets into one
topic-filterable stream. Static site on GitHub Pages; a GitHub Action refreshes
the feed on a schedule. No server, no scraping — every story links out to the
full article on the outlet's own site.

```
kiosk/
├── index.html                  # the app (reads feed.json)
├── feed.json                   # written by the Action; starts empty
├── fetch_feeds.py              # pulls feeds, writes feed.json
├── requirements.txt
└── .github/workflows/update-feed.yml
```

## How it works

- **index.html** is pure static. On load it fetches `feed.json`. If that's empty
  (before the first Action run) it shows bundled sample stories so the page
  always renders.
- **fetch_feeds.py** pulls recent articles per outlet/topic and writes `feed.json`.
  - NYT uses the **Top Stories API** if `NYT_API_KEY` is set, otherwise NYT's
    public RSS.
  - Every other outlet uses Google News section-scoped feeds
    (`site:<domain>` + topic terms), so links resolve to the outlet's own site.
  - It only ever handles headlines, summaries, and links — never article bodies
    or paywalled content.
- **The Action** runs `fetch_feeds.py` every ~20 minutes and commits `feed.json`.

## Setup (one time, ~5 min)

1. **Create the repo** and push these files.
2. **Turn on Pages:** repo → *Settings → Pages* → Source = *Deploy from a branch*,
   Branch = `main` / `/ (root)` → Save. Your site will be at
   `https://<your-username>.github.io/kiosk/`.
3. **(Recommended) Add your NYT key:** repo → *Settings → Secrets and variables →
   Actions → New repository secret*. Name it exactly `NYT_API_KEY`, paste the key
   from developer.nytimes.com (Top Stories API enabled). Without it, NYT falls
   back to public RSS — still works, just less rich.
4. **Run it once:** repo → *Actions → Update Kiosk feed → Run workflow*.
   After it finishes, `feed.json` is populated and the site goes live.

## Outlets & topics

Edit the `OUTLETS` dict in `fetch_feeds.py` to add/remove sources or change which
topics each one contributes. To add an outlet, add a line like:

```python
"standard": {"domain": "sfstandard.com", "topics": ["breaking", "food"], "lang": "en"},
```

and add its id/label/color to the `OUTLETS` array in `index.html` so it gets a
toggle chip. Topic terms live in `TOPIC_TERMS`.

Current sources: NYT, WSJ, LA Times, SF Chronicle, SFGATE, Boston Globe,
Buffalo News, Paris Match (French), AP, NPR.

## Notes

- **Freshness:** the feed is as current as the last Action run. GitHub's scheduled
  Actions realistically fire every 15–30 min and can lag under load. Trigger a
  manual run anytime from the Actions tab.
- **Paywalls:** NYT / WSJ / LA Times / SF Chronicle / Boston Globe links open the
  full article only if you're signed in on that site. SFGATE, Buffalo News,
  Paris Match, AP, and NPR are free to read.
- **Tuning:** `PER_FEED`, `TOTAL_CAP`, and `WINDOW_DAYS` at the top of
  `fetch_feeds.py` control volume and recency.
