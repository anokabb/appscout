# appscout

Tracks App Store charts daily and ranks build ideas (free apps that earn through in-app purchases).
Python 3.9+, standard library only. No API keys needed.

## Use
    python3 -m appscout run                 # fetch today's charts + write reports/YYYY-MM-DD.md
    python3 -m appscout fetch               # fetch only
    python3 -m appscout report [--date D]   # rebuild a report from stored data
    python3 -m appscout dashboard           # local dashboard at http://appsearch.local (local data or GitHub data branch)
    python3 -m appscout enrich              # refresh icons, screenshots and ratings for stored apps (no chart fetch)
    python3 -m appscout schedule --hour 8   # writes a launchd plist and prints the enable command
    python3 -m unittest discover -s tests

## Config (config.json)
primary_country (main market, drives the top list), abroad_ideas, max_ratings_by_country (per-storefront competition ceiling), countries (us, ca, gb, de, fr, nl, ch, se, no, dk only), genres (App Store genre ids), max_ratings (competition ceiling), top_ideas, history_days.
Apple caps genre charts at 100 entries, so chart_limit should stay at 100.

## Provider interface
`appscout/providers/base.py` defines `Provider` (fetch_chart, fetch_apps, optional fetch_estimates).
To add a paid source (Appfigures, GetAppNiche, ...): subclass Provider, set `supports_estimates = True`,
implement `fetch_estimates` and register it in `providers/__init__.py`, then set `"provider"` in config.json.
Estimated revenue is stored and shown in the report.

## Limits
Rank is a proxy for revenue. The free feeds don't expose the in-app purchase list, so check each idea's App Store
page. Momentum and new-entrant signals need at least two snapshots a few days apart.

## Dashboard
`python3 -m appscout dashboard [--port N] [--no-open]` serves a page on loopback only (reachable as appsearch.local after a one-time `sudo sh scripts/setup_hostname.sh`, which adds a hosts entry and redirects port 80 to the dashboard port; undo with `--remove`). Switch between **Local data**
(your own runs) and **GitHub data** (the `data` branch, downloaded with the `gh` CLI via *Refresh from GitHub*; set
`github_repo` in config.json). App links open in a new tab. Tabs: top ideas (filters, search, sort), rising abroad, genres, movers.

The dashboard shows app icons and screenshots (served from Apple's image CDN only), a details drawer, card and table layouts,
and supports deep links: `#tab=abroad|genres|movers`, `#view=table`, `#open=<app id>`.

## Hosted dashboard (GitHub Pages)

Each daily run also builds a static copy of the dashboard (`python3 -m appscout export --out site`) and deploys it to
GitHub Pages. The public copy shows the latest snapshot only, with the top 150 ideas per country. The Pages site is
public even though the repo is private.

## Saved apps

Press **Save** on any app (list, table or details panel) and it appears under the **Saved** tab, where you can set a status
(idea, researching, building, shipped, dropped) and write notes.

Storage: set `saved_repo` in `config.json` to a **private** repo (`owner/name`). The list is then kept in its `saved.json`:
- **Local dashboard:** reads and writes it with your `gh` login (a copy is cached in `data/saved.json` for offline use).
- **Hosted Pages copy:** works in the browser only until you open the Saved tab and paste a fine-grained access token
  limited to that one repo with *Contents: read and write*. The token stays in that browser's localStorage.
Without `saved_repo`, the local dashboard keeps the list in `data/saved.json` and the hosted copy in the browser.
Writes to the local API are rejected unless the request comes from the dashboard itself.

## Where data lives

GitHub is the source of truth: the daily workflow stores snapshots on the `data` branch (public), and saved apps live in the
private `saved_repo`. `python3 -m appscout dashboard` downloads the latest GitHub data on start and defaults to the
"GitHub data" view; "Local data" is only for runs you do on this Mac.

## Run status and page memory

- **Runs tab / status pill:** the header shows whether the daily workflow is running, succeeded or failed, and the **Runs**
  tab lists the last 10 runs with a log link, the failing step for failed runs, and the report for successful ones. It reads
  GitHub's public API from the browser (no token; GitHub allows about 60 such calls per hour per IP, and the page only
  polls every 45 seconds while a run is active).
- **Refresh keeps your place:** tab, country, genre, search, sort, max ratings, hide-complex, list/table, snapshot date,
  data source and the open app are stored in the URL (`#tab=ideas&country=gb&genre=Education&sort=ratings`), so a refresh or a
  shared link shows the same page.

**Run now:** the Runs tab has a *Run now* button that starts a manual run of the daily workflow. The local dashboard does it
with your `gh` login. The hosted copy needs the token from the Saved tab to also have *Actions: read and write* on this repo.
