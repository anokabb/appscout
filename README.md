# appscout

Tracks App Store charts daily and ranks build ideas (free apps that earn through in-app purchases).
Python 3.9+, standard library only. No API keys needed.

## Use
    python3 -m appscout run                 # fetch today's charts + write reports/YYYY-MM-DD.md
    python3 -m appscout fetch               # fetch only
    python3 -m appscout report [--date D]   # rebuild a report from stored data
    python3 -m appscout dashboard           # local dashboard at http://127.0.0.1:8765 (local data or GitHub data branch)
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
`python3 -m appscout dashboard [--port N] [--no-open]` serves a page on 127.0.0.1 only. Switch between **Local data**
(your own runs) and **GitHub data** (the `data` branch, downloaded with the `gh` CLI via *Refresh from GitHub*; set
`github_repo` in config.json). App links open in a new tab. Tabs: top ideas (filters, search, sort), rising abroad, genres, movers.
