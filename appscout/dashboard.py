"""Local dashboard: a small HTTP server bound to 127.0.0.1 (stdlib only)."""
from __future__ import annotations

import dataclasses
import json
import re
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Dict, Optional
from urllib.parse import parse_qs, urlparse

from . import github_sync
from .analyze import build_ideas, genre_summary, movers, rising_abroad
from .config import Config, load_config
from .db import Database
from .saved import clean_entry, get_store

STATIC = Path(__file__).resolve().parent / "static"
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class AppError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _int(value: Optional[str], default: Optional[int] = None) -> Optional[int]:
    if value in (None, ""):
        return default
    try:
        return max(0, int(value))
    except ValueError:
        raise AppError("invalid number: %r" % value)


def open_db(cfg: Config, source: str) -> Database:
    if source == "local":
        path = cfg.db_file
    elif source == "github":
        path = github_sync.CACHE_DB
    else:
        raise AppError("unknown source %r" % source)
    if not path.exists():
        hint = "Run `python3 -m appscout run` first." if source == "local" else "Click 'Refresh from GitHub'."
        raise AppError("No %s data yet. %s" % (source, hint), 404)
    return Database(path)


def effective_cfg(cfg: Config, country: str, max_ratings: Optional[int]) -> Config:
    if max_ratings is None:
        return cfg
    limits = dict(cfg.max_ratings_by_country)
    for c in (cfg.countries if country == "all" else [country]):
        limits[c] = max_ratings
    return dataclasses.replace(cfg, max_ratings_by_country=limits)


def resolve_date(db: Database, requested: str) -> str:
    dates = db.snapshot_dates()
    if not dates:
        raise AppError("Database has no snapshots.", 404)
    if requested:
        if not DATE_RE.match(requested) or requested not in dates:
            raise AppError("no snapshot for %r" % requested, 404)
        return requested
    return dates[-1]


def safe_image_url(url: str) -> str:
    """Only Apple's image CDN is allowed, so a bad row can't make the page load arbitrary hosts."""
    try:
        u = urlparse(url or "")
    except ValueError:
        return ""
    host = u.hostname or ""
    if u.scheme == "https" and (host == "mzstatic.com" or host.endswith(".mzstatic.com")):
        return url
    return ""


def _idea(i) -> dict:
    d = dataclasses.asdict(i)
    # only ever hand out genuine App Store links and Apple CDN images
    if not d["url"].startswith("https://apps.apple.com/"):
        d["url"] = ""
    d["icon_url"] = safe_image_url(d["icon_url"])
    d["screenshots"] = [u for u in (safe_image_url(x) for x in d["screenshots"]) if u]
    return d


def handle_api(cfg: Config, path: str, q: Dict[str, str]) -> dict:
    source = q.get("source", "local")
    if path == "/api/meta":
        out = {"countries": cfg.countries, "primary": cfg.primary_country,
               "genres": list(cfg.genres.values()),
               "limits": {c: cfg.ratings_limit(c) for c in cfg.countries},
               "github_repo": cfg.github_repo, "saved_repo": cfg.saved_repo, "runs_repo": cfg.github_repo, "github_cache": github_sync.cached_meta(),
               "local_available": cfg.db_file.exists(), "dates": [], "error": ""}
        try:
            db = open_db(cfg, source)
            try:
                out["dates"] = db.snapshot_dates()
            finally:
                db.close()
        except AppError as e:
            out["error"] = str(e)
        return out
    if path == "/api/refresh":
        if not cfg.github_repo:
            raise AppError("Set github_repo in config.json.")
        try:
            return {"ok": True, "meta": github_sync.refresh(cfg.github_repo)}
        except RuntimeError as e:
            raise AppError(str(e), 502)

    db = open_db(cfg, source)
    try:
        date = resolve_date(db, q.get("date", ""))
        country = q.get("country", cfg.primary_country)
        if country != "all" and country not in cfg.countries:
            raise AppError("unknown country %r" % country)
        cfg2 = effective_cfg(cfg, country, _int(q.get("max_ratings")))
        if path == "/api/ideas":
            ideas = build_ideas(db, cfg2, date)
            if country != "all":
                ideas = [i for i in ideas if i.country == country]
            genre, text = q.get("genre", ""), q.get("q", "").strip().lower()
            if genre:
                ideas = [i for i in ideas if i.genre == genre]
            if text:
                ideas = [i for i in ideas if text in i.name.lower() or text in i.seller.lower()]
            if q.get("hide_complex") == "1":
                ideas = [i for i in ideas if not any(f.startswith("complex") for f in i.flags)]
            keys = {"score": lambda i: -i.score, "gross": lambda i: i.gross_rank,
                    "ratings": lambda i: i.rating_count, "climb": lambda i: -(i.rank_change or -999)}
            ideas.sort(key=keys.get(q.get("sort", "score"), keys["score"]))
            return {"date": date, "total": len(ideas), "items": [_idea(i) for i in ideas[:_int(q.get("limit"), 100)]]}
        if path == "/api/abroad":
            ideas = build_ideas(db, cfg2, date)
            rows = rising_abroad(db, cfg2, ideas, date)[:_int(q.get("limit"), cfg.abroad_ideas * 3)]
            return {"date": date, "primary": cfg.primary_country, "items": [
                {"idea": _idea(r["idea"]), "countries": r["countries"], "primary_rank": r["primary_rank"],
                 "in_primary": r["in_primary"], "rising": r["rising"], "multi": r["multi"]} for r in rows]}
        if path == "/api/genres":
            return {"date": date, "items": genre_summary(db, cfg2, date)}
        if path == "/api/movers":
            primary = movers(db, cfg2, date, [cfg.primary_country])
            others = movers(db, cfg2, date, [c for c in cfg.countries if c != cfg.primary_country])
            for m in (primary, others):
                for key in ("climbers", "new"):
                    for row in m[key]:
                        row["icon_url"] = safe_image_url(row.get("icon_url", ""))
                        if not row.get("url", "").startswith("https://apps.apple.com/"):
                            row["url"] = ""
            return {"date": date, "primary": primary, "others": others}
    finally:
        db.close()
    raise AppError("not found", 404)


ALLOWED_HOSTS = {"127.0.0.1", "localhost", "appsearch.local", "appscout.localhost"}


class Handler(BaseHTTPRequestHandler):
    cfg: Config = None  # set by serve()
    last_run = 0.0

    def log_message(self, fmt, *args):  # keep the terminal quiet
        pass

    def _send(self, status: int, body: bytes, ctype: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data: https://*.mzstatic.com; connect-src 'self' https://api.github.com; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def _trusted_request(self) -> bool:
        """Block cross-site writes: a web page open in another tab must not be able to edit the saved list."""
        host = (self.headers.get("Host") or "").split(":")[0].lower()
        if host not in ALLOWED_HOSTS:
            return False
        origin = self.headers.get("Origin")
        if origin:
            o = urlparse(origin)
            if (o.hostname or "").lower() not in ALLOWED_HOSTS:
                return False
        return (self.headers.get("Content-Type") or "").split(";")[0].strip() == "application/json"

    def do_POST(self):
        url = urlparse(self.path)
        try:
            if url.path not in ("/api/saved", "/api/saved/delete", "/api/run"):
                return self._send(404, b"not found", "text/plain")
            if not self._trusted_request():
                return self._send(403, json.dumps({"error": "forbidden"}).encode("utf-8"), "application/json")
            if url.path == "/api/run":
                if not self.cfg.github_repo:
                    raise ValueError("Set github_repo in config.json.")
                now = time.time()
                if now - Handler.last_run < 30:  # guard against double clicks
                    return self._send(429, json.dumps({"error": "A run was just started. Give it a moment."}).encode("utf-8"), "application/json")
                github_sync.dispatch(self.cfg.github_repo)
                Handler.last_run = now
                return self._send(200, json.dumps({"ok": True}).encode("utf-8"), "application/json")
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > 64 * 1024:
                return self._send(413, json.dumps({"error": "bad body size"}).encode("utf-8"), "application/json")
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(body, dict):
                raise ValueError("expected an object")
            store = get_store(self.cfg)
            if url.path == "/api/saved/delete":
                if isinstance(body.get("app_id"), bool) or not isinstance(body.get("app_id"), int):
                    raise ValueError("app_id must be an integer")
                store.remove(body["app_id"])
            else:
                store.upsert(clean_entry(body, safe_image_url))
            self._send(200, json.dumps({"ok": True}).encode("utf-8"), "application/json")
        except RuntimeError as e:
            self._send(502, json.dumps({"error": str(e)}).encode("utf-8"), "application/json")
        except (ValueError, UnicodeDecodeError) as e:
            self._send(400, json.dumps({"error": str(e)}).encode("utf-8"), "application/json")
        except Exception as e:
            self._send(500, json.dumps({"error": "internal error: %s" % type(e).__name__}).encode("utf-8"), "application/json")

    def do_GET(self):
        url = urlparse(self.path)
        try:
            if url.path == "/":
                return self._send(200, (STATIC / "dashboard.html").read_bytes(), "text/html; charset=utf-8")
            if url.path == "/api/saved":
                return self._send(200, json.dumps({"items": get_store(self.cfg).load(), "synced": bool(self.cfg.saved_repo)}).encode("utf-8"), "application/json")
            if url.path.startswith("/api/"):
                q = {k: v[0] for k, v in parse_qs(url.query).items()}
                data = handle_api(self.cfg, url.path, q)
                return self._send(200, json.dumps(data).encode("utf-8"), "application/json")
            self._send(404, b"not found", "text/plain")
        except AppError as e:
            self._send(e.status, json.dumps({"error": str(e)}).encode("utf-8"), "application/json")
        except Exception as e:  # never leak a stack trace to the browser
            self._send(500, json.dumps({"error": "internal error: %s" % type(e).__name__}).encode("utf-8"), "application/json")


def _pretty_url_works(port):
    """True when appsearch.local resolves to this Mac and port 80 is redirected to our port."""
    import socket
    try:
        if socket.gethostbyname("appsearch.local") != "127.0.0.1":
            return False
        with socket.create_connection(("127.0.0.1", 80), timeout=0.5):
            return True
    except OSError:
        return False


def serve(port: Optional[int] = None, open_browser: bool = True) -> None:
    cfg = load_config()
    port = port or cfg.dashboard_port
    Handler.cfg = cfg
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)  # loopback only
    if cfg.github_repo:  # GitHub is the source of truth: start with its latest data
        try:
            github_sync.refresh(cfg.github_repo)
        except RuntimeError as e:
            print("Could not refresh from GitHub (using the last copy): %s" % e)
    direct = "http://127.0.0.1:%d/" % port
    url = direct
    if _pretty_url_works(port):  # set up once with scripts/setup_hostname.sh
        url = "http://appsearch.local/"
    print("Dashboard running at %s (Ctrl+C to stop)" % url)
    if url != direct:
        print("Direct address: %s" % direct)
    else:
        print("Tip: run `sudo sh scripts/setup_hostname.sh` once to use http://appsearch.local")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
