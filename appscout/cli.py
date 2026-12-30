from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

from .analyze import build_ideas
from .config import ROOT, load_config
from .db import Database
from .providers import get_provider
from .providers.base import FREE, GROSSING


def cmd_fetch(cfg, db) -> str:
    provider = get_provider(cfg.provider, cfg.request_delay_seconds)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for country in cfg.countries:
        seen = set()
        for genre_id, genre_name in cfg.genres.items():
            for chart in (GROSSING, FREE):
                entries = provider.fetch_chart(country, chart, genre_id, cfg.chart_limit)
                db.save_chart(today, country, chart, genre_id, entries)
                print("  %s %-16s %-8s %d apps" % (country, genre_name, chart, len(entries)))
                if chart == GROSSING:
                    seen.update(e.app_id for e in entries)
        ids = sorted(seen)
        print("  fetching details for %d grossing apps..." % len(ids))
        db.save_apps(country, provider.fetch_apps(ids, country), now_iso)
        if provider.supports_estimates:
            db.save_estimates(today, country, provider.fetch_estimates(ids, country))
    return today


def cmd_enrich(cfg, db) -> None:
    """Re-read details (icons, screenshots, ratings) for every app already stored. No chart fetching."""
    provider = get_provider(cfg.provider, cfg.request_delay_seconds)
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    by_country = {}
    for r in db.known_apps():
        by_country.setdefault(r["country"], []).append(r["app_id"])
    for country, ids in by_country.items():
        print("  %s: refreshing %d apps" % (country, len(ids)))
        db.save_apps(country, provider.fetch_apps(sorted(ids), country), now_iso)


def cmd_report(cfg, db, snap_date: str = "") -> Path:
    from .report import render_report
    snap_date = snap_date or db.latest_date()
    if not snap_date:
        raise SystemExit("No data yet. Run `python3 -m appscout fetch` first.")
    ideas = build_ideas(db, cfg, snap_date)
    text = render_report(db, cfg, snap_date, ideas)
    cfg.reports_path.mkdir(parents=True, exist_ok=True)
    path = cfg.reports_path / ("%s.md" % snap_date)
    path.write_text(text)
    return path


def cmd_schedule(hour: int) -> None:
    label = "com.appscout.daily"
    plist = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>{label}</string>
<key>ProgramArguments</key><array><string>{py}</string><string>-m</string><string>appscout</string><string>run</string></array>
<key>WorkingDirectory</key><string>{root}</string>
<key>StartCalendarInterval</key><dict><key>Hour</key><integer>{hour}</integer><key>Minute</key><integer>0</integer></dict>
<key>StandardOutPath</key><string>{root}/data/run.log</string>
<key>StandardErrorPath</key><string>{root}/data/run.log</string>
</dict></plist>
""".format(label=label, py=sys.executable, root=ROOT, hour=hour)
    out = ROOT / ("%s.plist" % label)
    out.write_text(plist)
    print("Wrote %s" % out)
    print("To enable (runs daily at %02d:00):" % hour)
    print("  cp %s ~/Library/LaunchAgents/ && launchctl load ~/Library/LaunchAgents/%s.plist" % (out, out.name))
    print("To disable: launchctl unload ~/Library/LaunchAgents/%s.plist" % out.name)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="appscout", description="Analyse App Store charts for build ideas.")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("fetch", help="download today's charts and app details")
    r = sub.add_parser("report", help="build a report from stored data")
    r.add_argument("--date", default="", help="snapshot date YYYY-MM-DD (default: latest)")
    sub.add_parser("enrich", help="refresh icons, screenshots and ratings for stored apps (no chart fetch)")
    sub.add_parser("run", help="fetch, then report (use this for the daily job)")
    d = sub.add_parser("dashboard", help="start the local dashboard (local data or the GitHub data branch)")
    d.add_argument("--port", type=int, default=0)
    d.add_argument("--no-open", action="store_true", help="do not open the browser")
    e = sub.add_parser("export", help="write a static copy of the dashboard (for GitHub Pages)")
    e.add_argument("--out", default="site", help="output folder (default: site)")
    s = sub.add_parser("schedule", help="generate a launchd plist for a daily run")
    s.add_argument("--hour", type=int, default=8)
    args = p.parse_args(argv)

    if args.cmd == "dashboard":
        from .dashboard import serve
        serve(args.port or None, not args.no_open)
        return 0
    if args.cmd == "schedule":
        cmd_schedule(args.hour)
        return 0
    cfg = load_config()
    if args.cmd == "export":
        from .export import export_site
        print("Wrote static site to %s" % export_site(cfg, Path(args.out)))
        return 0
    db = Database(cfg.db_file)
    try:
        if args.cmd in ("fetch", "run"):
            print("Fetching charts...")
            cmd_fetch(cfg, db)
        if args.cmd == "enrich":
            print("Refreshing app details...")
            cmd_enrich(cfg, db)
        if args.cmd in ("report", "run"):
            path = cmd_report(cfg, db, getattr(args, "date", ""))
            print("Report written to %s" % path)
    finally:
        db.close()
    return 0
