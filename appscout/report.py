from __future__ import annotations

from typing import List

from .analyze import Idea, genre_summary, movers, rising_abroad
from .config import Config
from .db import Database


def _fmt_ratings(n: int) -> str:
    return "{:,}".format(n)


def _idea_lines(n: int, i: Idea, heading: str = "###") -> List[str]:
    lines = ["%s %d. %s  (score %.2f)" % (heading, n, i.name, i.score)]
    lines.append("- %s | %s | grossing #%d%s | %s ratings%s" % (
        i.genre, i.country.upper(), i.gross_rank,
        " | free #%d" % i.free_rank if i.free_rank else "",
        _fmt_ratings(i.rating_count),
        " | rating %.1f" % i.rating if i.rating else ""))
    lines.append("- Why: " + "; ".join(i.reasons))
    if i.flags:
        lines.append("- Watch: " + "; ".join(i.flags))
    if i.est_revenue:
        lines.append("- Est. monthly revenue: $%s" % "{:,.0f}".format(i.est_revenue))
    lines.append("- By %s | %.0f MB | %s" % (i.seller or "unknown", i.size_mb, i.url))
    lines.append("")
    return lines


def render_report(db: Database, cfg: Config, snap_date: str, ideas: List[Idea]) -> str:
    dates = db.snapshot_dates()
    lines = ["# App ideas report: %s" % snap_date, ""]
    lines.append("Provider: %s | Model: %s | Snapshots stored: %d" % (cfg.provider, cfg.monetization, len(dates)))
    lines.append("Rating limits (competition ceiling per storefront): " + ", ".join(
        "%s %s" % (c.upper(), _fmt_ratings(cfg.ratings_limit(c))) for c in cfg.countries))
    if len(dates) < 2:
        lines += ["", "> Only one snapshot so far. Rank momentum and new-entrant detection need history; they "
                      "will appear after the tool has run on a few different days."]
    primary = cfg.primary_country
    lines += ["", "## Top %d ideas in %s (main market)" % (cfg.top_ideas, primary.upper()), ""]
    top = [i for i in ideas if i.country == primary][:cfg.top_ideas]
    if not top:
        lines.append("No apps matched the filters. Raise `max_ratings_by_country` in config.json or add genres.")
        lines.append("")
    for n, i in enumerate(top, 1):
        lines += _idea_lines(n, i)
    others = [c for c in cfg.countries if c != primary]
    if others:
        lines += ["## Rising in other markets", "",
                  "Markets watched: %s. These are signals, not the main list. Apps not yet in the %s grossing "
                  "chart come first, since they may be a gap you can fill early." % (
                      ", ".join(c.upper() for c in others), primary.upper()), ""]
        abroad = rising_abroad(db, cfg, ideas, snap_date)[:cfg.abroad_ideas]
        if not abroad:
            lines += ["Nothing matched.", ""]
        for n, row in enumerate(abroad, 1):
            i = row["idea"]
            tags = []
            tags.append("not in %s grossing chart" % primary.upper() if not row["in_primary"]
                        else "already #%d grossing in %s" % (row["primary_rank"], primary.upper()))
            if row["rising"]:
                tags.append("rising")
            if row["multi"]:
                tags.append("charting in %d markets" % len(row["countries"]))
            lines.append("#### %d. %s  (score %.2f) [%s]" % (n, i.name, i.score, "; ".join(tags)))
            lines.append("- %s | grossing in %s | %s ratings%s" % (
                i.genre, ", ".join("%s #%d" % (c.upper(), rk) for c, rk in row["countries"]),
                _fmt_ratings(i.rating_count), " | rating %.1f" % i.rating if i.rating else ""))
            lines.append("- Why: " + "; ".join(i.reasons))
            if i.flags:
                lines.append("- Watch: " + "; ".join(i.flags))
            lines.append("- By %s | %.0f MB | %s" % (i.seller or "unknown", i.size_mb, i.url))
            lines.append("")
    lines += ["## Genre overview (free apps in the grossing chart)", "",
              "| Country | Genre | Apps | Limit | Within limit | Under 2,000 ratings | Median ratings |",
              "|---|---|---|---|---|---|---|"]
    for r in genre_summary(db, cfg, snap_date):
        lines.append("| %s | %s | %d | %s | %d (%.0f%%) | %d | %s |" % (
            r["country"].upper(), r["genre"], r["free_grossing_apps"], _fmt_ratings(r["limit"]), r["within_limit"],
            r["share_within_limit"] * 100, r["under_2000"], _fmt_ratings(r["median_ratings"])))
    for title, countries in (("Movers in %s" % primary.upper(), [primary]),
                             ("Movers in other markets", others)):
        if not countries:
            continue
        m = movers(db, cfg, snap_date, countries)
        if not m["past_date"]:
            continue
        lines += ["", "## %s since %s" % (title, m["past_date"]), "", "**Climbers**", ""]
        lines += ["- %s (%s, %s): up %d to #%d, %s ratings" % (
            x_["name"], x_["genre"], x_["country"].upper(), x_["change"], x_["rank"], _fmt_ratings(x_["ratings"]))
            for x_ in m["climbers"]] or ["- none"]
        lines += ["", "**New in grossing chart**", ""]
        lines += ["- %s (%s, %s): #%d, %s ratings" % (
            x_["name"], x_["genre"], x_["country"].upper(), x_["rank"], _fmt_ratings(x_["ratings"]))
            for x_ in m["new"]] or ["- none"]
    lines += ["", "---", "Rank is a proxy for revenue, not revenue. Validate an idea by reading the app's reviews and "
              "checking its in-app purchase list on the App Store page before building."]
    return "\n".join(lines) + "\n"
