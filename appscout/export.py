"""Static export of the dashboard for GitHub Pages (no server needed)."""
import json
import shutil
from pathlib import Path

from .config import Config
from .dashboard import STATIC, handle_api


def export_site(cfg: Config, out: Path) -> Path:
    """Write index.html plus data/*.json for the latest snapshot into `out`."""
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    (out / "data").mkdir(parents=True)
    q = {"source": "local", "country": "all", "limit": "100000"}
    payloads = {
        "meta": handle_api(cfg, "/api/meta", {"source": "local"}),
        "ideas": handle_api(cfg, "/api/ideas", q),
        "abroad": handle_api(cfg, "/api/abroad", {"source": "local", "limit": "60"}),
        "genres": handle_api(cfg, "/api/genres", {"source": "local"}),
        "movers": handle_api(cfg, "/api/movers", {"source": "local"}),
    }
    # Keep the page light: best 150 ideas per country (the list is already sorted by score).
    kept, seen = [], {}
    for item in payloads["ideas"]["items"]:
        seen[item["country"]] = seen.get(item["country"], 0) + 1
        if seen[item["country"]] <= 150:
            kept.append(item)
    payloads["ideas"]["items"], payloads["ideas"]["total"] = kept, len(kept)
    payloads["meta"].update({"github_repo": "", "github_cache": None, "saved_repo": cfg.saved_repo, "runs_repo": cfg.github_repo})
    # The public copy has no GitHub/local toggle and only the newest snapshot.
    payloads["meta"]["dates"] = payloads["meta"]["dates"][-1:]
    for name, data in payloads.items():
        (out / "data" / (name + ".json")).write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    html = (STATIC / "dashboard.html").read_text(encoding="utf-8")
    html = html.replace("<html lang=\"en\">", "<html lang=\"en\" data-static=\"1\">", 1)
    csp = ("default-src 'self'; img-src 'self' data: https://*.mzstatic.com; style-src 'self' 'unsafe-inline'; "
           "script-src 'self' 'unsafe-inline'; connect-src 'self' https://api.github.com; base-uri 'none'; form-action 'none'")
    html = html.replace("<head>", "<head>\n<meta http-equiv=\"Content-Security-Policy\" content=\"%s\">" % csp, 1)
    (out / "index.html").write_text(html, encoding="utf-8")
    (out / ".nojekyll").write_text("")
    return out
