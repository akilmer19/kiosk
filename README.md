# Kiosk

A personal news reader that pulls headlines from your outlets into one
topic-filterable stream. Static site on GitHub Pages; a GitHub Action refreshes
the feed on a schedule. No server, no scraping — every story links out to the
full article on the outlet's own site.

```
kiosk/
├── index.html                  # the app (reads topics.json + connectors.json + feed.json)
├── connectors.json             # the source catalog
├── topics.json                 # the topic catalog (labels + search terms)
├── feed.json                   # written by the Action; starts empty
├── fetch_feeds.py              # reads the catalogs, writes feed.json
├── requirements.txt
└── .github/workflows/update-feed.yml
```

## How it works

- **connectors.json** is the catalog of supported sources. Each connector has an
  id, label, color, group, the topics it covers, and how it's fetched. Both the
  fetcher and the app read it, so adding a source is a one-line change.
- **fetch_feeds.py** loops the catalog and writes `feed.json`.
  - `{"type":"nyt"}` → NYT Top Stories API if `NYT_API_KEY` is set, else NYT RSS.
  - `{"type":"gnews","domain":"x.com"}` → Google News section feeds for that site.
  - Headlines, summaries, links only — never article bodies or paywalled content.
  - **Story clustering:** before writing, it collapses the same event across
    outlets into one story (by headline-token overlap) and tags the primary with
    the other outlets as `also`, so the feed shows "Also in AP, Guardian".
- **index.html** fetches `connectors.json` (for the chips + the Add-source search)
  and `feed.json` (the articles). Before the first Action run, or in preview, it
  falls back to a built-in core list and sample stories so it always renders.
- **topics.json** is the topic catalog: each topic's label and the search terms
  the fetcher uses for it. Both the fetcher and the app read it, so adding a
  topic is a one-line change (then add that topic id to the connectors that
  should cover it).
- **Each visitor builds their own copy from scratch:** a fresh visitor starts
  with nothing selected, then via **+ Add source** adds publications (or a
  starter pack, or a bundle they save), picks topics, and can create their own
  **keyword channels** via **+ Add section** (e.g. "almond farming") — a
  client-side filter over the feed. Sources, sections, channels, saved bundles,
  read state, and theme all save to that person's browser (localStorage).
  Everyone shares one fetched `feed.json`.
- **Reading features** (all client-side, all free): **All / Unread / Saved**
  views, a **star** to save any story for later, an **in-feed search** box, a
  **Mark all read**, and **Share** — which encodes your sources/sections/channels
  into a link anyone can open to load your exact Kiosk.
- **The Action** runs `fetch_feeds.py` every ~20 min and commits `feed.json`.

## Setup (one time)

1. Push these files to a repo.
2. **Pages:** Settings → Pages → Deploy from a branch → `main` / `/ (root)`.
3. **Let the Action commit:** Settings → Actions → General → Workflow permissions
   → **Read and write**.
4. *(Optional)* Settings → Secrets and variables → Actions → add `NYT_API_KEY`.
5. Actions → **Update Kiosk feed** → **Run workflow**. Site goes live at
   `https://<username>.github.io/kiosk/`.

## Adding a source (a "connector")

Add one object to `connectors.json` — that's it. Both the fetcher and the
search picker pick it up on the next run:

```json
{"id":"theverge","label":"The Verge","short":"The Verge","color":"#5b21b6",
 "lang":"en","group":"National",
 "topics":["business","art"],"source":{"type":"gnews","domain":"theverge.com"}}
```

- Every connector in the catalog is available to add via search; nobody is
  pre-selected — each visitor builds their own Kiosk.
- `group` controls where it appears in the Add-source list.
- `topics` must be from: breaking, business, sports, food, art, travel.
- `source` is `{"type":"nyt"}` or `{"type":"gnews","domain":"..."}`.

## Adding a section

(The app labels topics as **Sections**.) Add one object to `topics.json`, then
list that topic id on whichever connectors
should cover it (and, for NYT, it maps to a Top Stories section automatically if
one matches):

```json
{"id":"science","label":"Science","terms":"science OR research OR climate"}
```

`terms` is the Google News query used for `gnews` sources. Topic ids must be
lowercase, single-word. Visitors' own **keyword channels** are separate — those
are created in-app and never touch these files.

## Notes

- **Freshness:** the feed is as current as the last Action run (GitHub cron
  realistically fires every 15–30 min and can lag). Run it by hand anytime.
- **Paywalls:** NYT / WSJ / LA Times / SF Chronicle / Boston Globe / WaPo / FT
  open fully only if you're signed in there. AP, NPR, SFGATE, Guardian, BBC,
  Reuters, Eater, etc. are free.
- **Tuning:** `PER_FEED`, `TOTAL_CAP`, `WINDOW_DAYS` at the top of
  `fetch_feeds.py` control volume and recency. More connectors = a longer Action
  run; if it gets slow, trim `PER_FEED` or the catalog.
