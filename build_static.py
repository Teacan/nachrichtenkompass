"""Statische Version für Cloudflare Pages bauen (und optional hochladen).

    python build_static.py              Feeds abrufen + Ordner dist/ erzeugen
    python build_static.py --deploy     ... und danach mit Wrangler zu Cloudflare Pages hochladen
    python build_static.py --no-fetch   nur aus der vorhandenen Datenbank exportieren

Cloudflare Pages liefert nur fertige Dateien aus. Deshalb werden alle Daten, die sonst der lokale
Server unter /api/... berechnet, hier vorab als JSON-Dateien geschrieben.
"""
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import server
from server import BY_ID, analysis, build_clusters, day_articles, db, month_payload, outlets_payload

DIST = os.path.join(server.BASE, "dist")
PROJECT = os.environ.get("CF_PAGES_PROJECT", "nachrichtenkompass")
DAYS_KEEP = 62      # so viele Tage rückwirkend werden veröffentlicht
SEARCH_DAYS = 10    # Suchindex umfasst die letzten N Tage


def write(rel, obj):
    path = os.path.join(DIST, *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))


def build():
    if os.path.exists(DIST):
        shutil.rmtree(DIST)
    shutil.copytree(server.STATIC, DIST)

    # Statischen Modus einschalten
    idx = os.path.join(DIST, "index.html")
    with open(idx, encoding="utf-8") as f:
        page = f.read()
    page = page.replace("</head>", "<script>window.STATIC_MODE = true;</script>\n</head>", 1)
    with open(idx, "w", encoding="utf-8") as f:
        f.write(page)

    # Icons
    os.makedirs(os.path.join(DIST, "icon"))
    for name in os.listdir(server.ICONS):
        shutil.copy(os.path.join(server.ICONS, name), os.path.join(DIST, "icon", name))

    today = analysis.berlin_day(datetime.now(timezone.utc))
    oldest = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=DAYS_KEEP)).strftime("%Y-%m-%d")
    with db() as con:
        days = [dict(r) for r in con.execute(
            "SELECT day, COUNT(*) n FROM articles WHERE day >= ? GROUP BY day ORDER BY day DESC", (oldest,))]
        last = con.execute("SELECT MAX(fetched) FROM articles").fetchone()[0]
        briefings = [dict(r) for r in con.execute("SELECT * FROM briefings WHERE day >= ?", (oldest,))]
        events = [dict(r) for r in con.execute(
            "SELECT * FROM events WHERE day >= ? ORDER BY day DESC, outlets DESC LIMIT 300", (oldest,))]

    out = outlets_payload()
    out["fetch"] = {"running": False, "last": last}
    out["static"] = True
    out["briefing_days"] = [b["day"] for b in briefings]
    write("api/outlets.json", out)
    write("api/days.json", days)

    for d in days:
        arts = day_articles(d["day"])
        write(f"api/day/{d['day']}.json", {"date": d["day"], "articles": arts, "clusters": build_clusters(d["day"], arts)})

    for ym in sorted({d["day"][:7] for d in days}):
        write(f"api/month/{ym}.json", month_payload(ym))

    for e in events:
        e["data"] = json.loads(e["data"])
    write("api/events.json", events)

    for b in briefings:
        write(f"api/briefing/{b['day']}.json", {"text": b["text"], "model": b["model"], "created": b["created"]})

    # Suchindex: Beiträge der letzten Tage (Zusammenfassung gekürzt)
    since = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=SEARCH_DAYS)).strftime("%Y-%m-%d")
    with db() as con:
        rows = [server._row(r) for r in con.execute(
            "SELECT * FROM articles WHERE day >= ? ORDER BY published DESC", (since,))]
    keep = ("id", "outlet", "title", "summary", "link", "author", "published", "day", "time_estimated", "topics", "people")
    write("api/search.json", [{k: (r[k][:280] if k == "summary" else r[k]) for k in keep} for r in rows])

    # Cloudflare: JSON nicht lange zwischenspeichern, Icons schon
    with open(os.path.join(DIST, "_headers"), "w", encoding="utf-8") as f:
        f.write("/api/*\n  Cache-Control: public, max-age=120\n/icon/*\n  Cache-Control: public, max-age=604800\n")

    size = sum(os.path.getsize(os.path.join(p, n)) for p, _, ns in os.walk(DIST) for n in ns)
    files = sum(len(ns) for _, _, ns in os.walk(DIST))
    print(f"dist/ erstellt: {files} Dateien, {size / 1e6:.1f} MB, {len(days)} Tage")


def deploy():
    npx = shutil.which("npx") or shutil.which("npx.cmd")
    cmd = [npx, "--yes", "wrangler", "pages", "deploy", DIST, "--project-name", PROJECT,
           "--branch", "main", "--commit-dirty=true"]
    print("Lade hoch:", " ".join(cmd[1:]))
    return subprocess.call(cmd)


if __name__ == "__main__":
    server.init_db()
    if "--no-fetch" not in sys.argv:
        server.ensure_icons()
        server.fetch_all()
    build()
    if "--deploy" in sys.argv:
        sys.exit(deploy())
