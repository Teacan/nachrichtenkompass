"""Nachrichtenkompass – lokaler Server.

Start:  python server.py      -> http://localhost:8777
Nur Python-Standardbibliothek nötig. Optional: `pip install anthropic` + `ant auth login`
(oder ANTHROPIC_API_KEY) für das KI-Tagesbriefing.
"""
import hashlib
import html
import json
import os
import re
import sqlite3
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import analysis
import fulltext
from outlets import BY_ID, DEFAULT_HIDDEN, EXCLUDED_INFO, LEANINGS, OUTLETS

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
ICONS = os.path.join(DATA, "icons")
STATIC = os.path.join(BASE, "static")
DB_PATH = os.path.join(DATA, "news.db")
PORT = int(os.environ.get("PORT", "8777"))
FETCH_INTERVAL = 10 * 60  # Sekunden
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Nachrichtenkompass/1.0"
EVENT_MIN_OUTLETS = 8      # ab so vielen Medienhäusern gilt eine Geschichte als "Ereignis"
MAJOR_MIN_OUTLETS = 12     # ab hier "Besonderes Ereignis"

os.makedirs(ICONS, exist_ok=True)
_db_lock = threading.Lock()
_cluster_cache = {}


# --------------------------------------------------------------------------- Datenbank
def db():
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS articles(
            id TEXT PRIMARY KEY, outlet TEXT, title TEXT, summary TEXT, link TEXT, author TEXT,
            image TEXT, published TEXT, day TEXT, fetched TEXT, time_estimated INTEGER,
            topics TEXT, people TEXT);
        CREATE INDEX IF NOT EXISTS idx_day ON articles(day);
        CREATE TABLE IF NOT EXISTS feed_status(outlet TEXT PRIMARY KEY, last_ok TEXT, last_error TEXT,
            last_count INTEGER, last_new INTEGER);
        CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY, day TEXT, kind TEXT, title TEXT, summary TEXT,
            outlets INTEGER, data TEXT);
        CREATE INDEX IF NOT EXISTS idx_ev_day ON events(day);
        CREATE TABLE IF NOT EXISTS briefings(day TEXT PRIMARY KEY, text TEXT, model TEXT, created TEXT);
        CREATE TABLE IF NOT EXISTS fulltexts(id TEXT PRIMARY KEY, paras TEXT, error TEXT, fetched TEXT);
        """)
        cols = {r[1] for r in con.execute("PRAGMA table_info(articles)")}
        if "img_checked" not in cols:
            con.execute("ALTER TABLE articles ADD COLUMN img_checked INTEGER DEFAULT 0")
            # vorhandene Bild-Links auf hohe Auflösung umstellen
            rows = con.execute("SELECT id, outlet, image FROM articles WHERE image != ''").fetchall()
            con.executemany("UPDATE articles SET image=? WHERE id=?",
                            [(upgrade_image(r["outlet"], r["image"]), r["id"]) for r in rows])
        con.execute("UPDATE articles SET image='' WHERE image LIKE '%.mp4%' OR image LIKE '%.m3u8%'")


# --------------------------------------------------------------------------- Bilder in hoher Auflösung
# Viele Feeds liefern nur Vorschaubilder. Wo das CDN größere Varianten anbietet, wird die URL umgeschrieben.
IMG_RULES = {
    "tagesspiegel": [(r"alternates/[A-Z0-9_]+?_W\d+/", "alternates/BASE_16_9_W1000/")],
    "ntv": [(r"/Img_\d+_\d+/\d+/", "/Img_16_9/1280/")],
    "zdf": [(r"~\d+x\d+", "~1280x720")],
    "zeit": [(r"/[a-z_]+__\d+x\d+$", "/wide__1300x731")],
    "dw": [(r"_\d+\.jpg$", "_605.jpg")],
    "rnd": [(r"width=\d+", "width=1440")],
    "taz": [(r"/picture/(\d+)/\d+/", r"/picture/\1/1200/")],
    "sz": [(r"width=\d+", "width=1600")],
    "jungewelt": [(r"/img/\d+/", "/img/1600/")],
}
# Medien, deren Feed-Bilder klein sind oder fehlen: Vorschaubild (og:image) von der Artikelseite holen
OG_OUTLETS = {"spiegel", "welt", "wdr", "rbb", "correctiv", "uebermedien", "volksverpetzer", "fr",
              "cicero", "tichy", "achgut", "compact"}


# Reihenfolge, in der Bilder für eine Geschichte bevorzugt werden (schärfste Quellen zuerst)
IMG_QUALITY = ["tagesschau", "faktenfinder", "mdr", "ndr", "zdf", "dlf", "sz", "rnd", "ntv", "stern", "spiegel",
               "zeit", "taz", "welt", "handelsblatt", "fr", "tagesspiegel"]


def upgrade_image(outlet, url):
    for pat, rep in IMG_RULES.get(outlet, []):
        url = re.sub(pat, rep, url)
    return url


def _og_image(link):
    try:
        req = urllib.request.Request(link, headers={"User-Agent": UA, "Accept": "text/html"})
        with urllib.request.urlopen(req, timeout=12) as r:
            page = r.read(400_000).decode("utf-8", "replace")
    except Exception:
        return ""
    for pat in (r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)',
                r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']',
                r'<meta[^>]+name=["\']twitter:image["\'][^>]+content=["\']([^"\']+)'):
        m = re.search(pat, page, re.I)
        if m:
            return html.unescape(m.group(1))
    return ""


def enrich_images():
    since = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat()
    with db() as con:
        rows = con.execute(
            f"""SELECT id, outlet, link FROM articles WHERE img_checked=0 AND published >= ?
                AND (image='' OR outlet IN ({','.join('?' * len(OG_OUTLETS))}))
                ORDER BY published DESC LIMIT 400""", (since, *OG_OUTLETS)).fetchall()
    if not rows:
        return
    with ThreadPoolExecutor(6) as ex:
        found = list(ex.map(lambda r: _og_image(r["link"]), rows))
    with _db_lock, db() as con:
        for r, img in zip(rows, found):
            if img.startswith("http"):
                con.execute("UPDATE articles SET image=?, img_checked=1 WHERE id=?", (upgrade_image(r["outlet"], img), r["id"]))
            else:
                con.execute("UPDATE articles SET img_checked=1 WHERE id=?", (r["id"],))
    _cluster_cache.clear()


# --------------------------------------------------------------------------- Feed-Parsing
def _local(tag):
    return tag.rsplit("}", 1)[-1].lower() if isinstance(tag, str) else ""


def _strip_html(s):
    s = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", s or "", flags=re.S | re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def _is_image(el):
    url = el.attrib.get("url", "")
    if not url:
        return False
    kind = (el.attrib.get("type") or el.attrib.get("medium") or "image").lower()
    return kind.startswith("image") and not re.search(r"\.(mp4|m3u8|mp3|webm)(\?|$)", url, re.I)


def _parse_date(s):
    if not s:
        return None
    s = s.strip()
    try:
        d = parsedate_to_datetime(s)
    except Exception:
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)


def parse_feed(raw: bytes):
    root = ET.fromstring(raw)
    items = []
    for el in root.iter():
        if _local(el.tag) not in ("item", "entry"):
            continue
        it = {"title": "", "link": "", "summary": "", "content": "", "date": None, "author": "", "image": "", "guid": ""}
        for ch in el:
            n = _local(ch.tag)
            txt = (ch.text or "").strip()
            if n == "title":
                it["title"] = _strip_html(txt)
            elif n == "link":
                href = ch.attrib.get("href")
                if href and ch.attrib.get("rel", "alternate") == "alternate":
                    it["link"] = href
                elif txt and not it["link"]:
                    it["link"] = txt
            elif n in ("description", "summary"):
                it["summary"] = txt
            elif n in ("encoded", "content") and not ch.attrib.get("url"):
                it["content"] = txt
            elif n in ("pubdate", "date", "published", "updated", "issued") and not it["date"]:
                it["date"] = _parse_date(txt)
            elif n in ("creator", "author"):
                it["author"] = txt or " ".join((c.text or "") for c in ch if _local(c.tag) == "name")
            elif n == "guid":
                it["guid"] = txt
            elif n in ("enclosure", "thumbnail", "content") and not it["image"] and _is_image(ch):
                it["image"] = ch.attrib["url"]
            elif n == "group":
                for g in ch:
                    if _local(g.tag) in ("content", "thumbnail") and not it["image"] and _is_image(g):
                        it["image"] = g.attrib["url"]
        if not it["image"]:
            m = re.search(r'<img[^>]+src="([^"]+)"', it["content"] + it["summary"])
            if m:
                it["image"] = html.unescape(m.group(1))
        summary = _strip_html(it["summary"]) or _strip_html(it["content"])
        it["summary"] = summary[:700]
        it["author"] = _strip_html(it["author"])[:120]
        if it["title"] and it["link"]:
            items.append(it)
    return items


# --------------------------------------------------------------------------- Abruf
def fetch_outlet(o):
    now = datetime.now(timezone.utc)
    try:
        req = urllib.request.Request(o["feed"], headers={"User-Agent": UA, "Accept": "application/rss+xml, application/xml, */*"})
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = r.read()
        items = parse_feed(raw)
    except Exception as e:
        with _db_lock, db() as con:
            con.execute("INSERT INTO feed_status(outlet,last_error) VALUES(?,?) ON CONFLICT(outlet) DO UPDATE SET last_error=excluded.last_error",
                        (o["id"], f"{now.isoformat()} – {e}"[:300]))
        return 0
    rows = []
    for it in items:
        aid = hashlib.sha1((o["id"] + "|" + (it["link"] or it["guid"])).encode()).hexdigest()[:16]
        est = 0
        d = it["date"]
        if d is None or d > now + timedelta(hours=1):
            d, est = now, 1
        text = f"{it['title']}. {it['summary']}"
        rows.append((aid, o["id"], it["title"], it["summary"], it["link"], it["author"], upgrade_image(o["id"], it["image"]),
                     d.isoformat(), analysis.berlin_day(d), now.isoformat(), est,
                     json.dumps(analysis.detect_topics(text), ensure_ascii=False),
                     json.dumps(analysis.detect_people(text), ensure_ascii=False)))
    with _db_lock, db() as con:
        before = con.total_changes
        con.executemany("""INSERT OR IGNORE INTO articles(id, outlet, title, summary, link, author, image, published, day,
                           fetched, time_estimated, topics, people) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""", rows)
        new = con.total_changes - before
        con.execute("""INSERT INTO feed_status(outlet,last_ok,last_error,last_count,last_new) VALUES(?,?,NULL,?,?)
                       ON CONFLICT(outlet) DO UPDATE SET last_ok=excluded.last_ok, last_error=NULL,
                       last_count=excluded.last_count, last_new=excluded.last_new""",
                    (o["id"], now.isoformat(), len(items), new))
    return new


_fetch_state = {"running": False, "last": None}


def fetch_all():
    if _fetch_state["running"]:
        return
    _fetch_state["running"] = True
    try:
        with ThreadPoolExecutor(12) as ex:
            total = sum(ex.map(fetch_outlet, OUTLETS))
        enrich_images()
        _fetch_state["last"] = datetime.now(timezone.utc).isoformat()
        today = analysis.berlin_day(datetime.now(timezone.utc))
        yday = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m-%d")
        for d in (yday, today):
            detect_events(d)
        print(f"[{time.strftime('%H:%M:%S')}] Abruf fertig – {total} neue Beiträge")
    finally:
        _fetch_state["running"] = False


def fetch_loop():
    while True:
        try:
            fetch_all()
        except Exception as e:
            print("Abruf-Fehler:", e)
        time.sleep(FETCH_INTERVAL)


def ensure_icons():
    for o in OUTLETS:
        path = os.path.join(ICONS, o["id"] + ".png")
        if os.path.exists(path):
            continue
        for url in (f"https://www.google.com/s2/favicons?domain={o['domain']}&sz=128",
                    f"https://icons.duckduckgo.com/ip3/{o['domain']}.ico"):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=10) as r:
                    data = r.read()
                if len(data) > 100:
                    with open(path, "wb") as f:
                        f.write(data)
                    break
            except Exception:
                continue


# --------------------------------------------------------------------------- Auswertung
def _row(r):
    d = dict(r)
    d["topics"] = json.loads(d["topics"] or "[]")
    d["people"] = json.loads(d["people"] or "[]")
    return d


def day_articles(day):
    with db() as con:
        return [_row(r) for r in con.execute("SELECT * FROM articles WHERE day=? ORDER BY published DESC", (day,))]


def build_clusters(day, arts):
    key = (day, len(arts))
    if key in _cluster_cache:
        return _cluster_cache[key]
    groups = analysis.cluster_articles(arts)
    clusters = []
    for g in groups:
        members = [arts[i] for i in g]
        outlets = sorted({m["outlet"] for m in members})
        owners = {BY_ID[o]["owner"].split("(")[0].strip() for o in outlets if o in BY_ID}
        lean = Counter(BY_ID[o]["leaning"] for o in outlets if o in BY_ID)
        topics = Counter(t for m in members for t in m["topics"])
        people = Counter(p for m in members for p in m["people"])
        # repräsentativer Artikel: von großem Medium mit längster Zusammenfassung, früh veröffentlicht
        lead = max(members, key=lambda m: (len(m["summary"] or "") > 80, BY_ID.get(m["outlet"], {}).get("size") == "groß",
                                           len(m["summary"] or "")))
        first = min(members, key=lambda m: m["published"])
        clusters.append({
            "id": lead["id"], "title": lead["title"], "summary": lead["summary"],
            "images": [m["image"] for m in sorted((m for m in members if m["image"]),
                                                  key=lambda m: IMG_QUALITY.index(m["outlet"]) if m["outlet"] in IMG_QUALITY else 99)][:5],
            "articles": [m["id"] for m in sorted(members, key=lambda m: m["published"])],
            "outlets": outlets, "outlet_count": len(outlets), "independent_owners": len(owners),
            "leanings": {k: lean.get(k, 0) for k in LEANINGS},
            "topics": [t for t, _ in topics.most_common(3)], "people": [p for p, _ in people.most_common(6)],
            "first_published": first["published"], "first_outlet": first["outlet"],
            "last_published": max(m["published"] for m in members),
        })
    clusters.sort(key=lambda c: (-c["outlet_count"], -len(c["articles"])))
    if len(_cluster_cache) > 200:
        _cluster_cache.clear()
    _cluster_cache[key] = clusters
    return clusters


def detect_events(day):
    arts = day_articles(day)
    if not arts:
        return
    clusters = build_clusters(day, arts)
    rows = []
    for c in clusters:
        if c["outlet_count"] < EVENT_MIN_OUTLETS:
            break
        kind = "besonders" if c["outlet_count"] >= MAJOR_MIN_OUTLETS else "top"
        rows.append((f"{day}-{c['id']}", day, kind, c["title"], c["summary"], c["outlet_count"],
                     json.dumps({k: c[k] for k in ("outlets", "leanings", "topics", "people", "articles",
                                                     "first_published", "images", "independent_owners")}, ensure_ascii=False)))
    # Themen-Ausschläge: deutlich mehr Beiträge zu einem Thema als im Schnitt der letzten 14 Tage
    with db() as con:
        hist = con.execute("SELECT day, topics FROM articles WHERE day BETWEEN ? AND ?",
                           ((datetime.strptime(day, "%Y-%m-%d") - timedelta(days=14)).strftime("%Y-%m-%d"), day)).fetchall()
    per_day = defaultdict(Counter)
    for r in hist:
        per_day[r["day"]].update(json.loads(r["topics"] or "[]"))
    totals = Counter(r["day"] for r in hist)
    past_days = [d for d in per_day if d != day and totals[d] >= 150]  # nur Tage mit vollständigen Daten
    if len(past_days) >= 5:
        for topic, n in per_day[day].items():
            avg = sum(per_day[d][topic] for d in past_days) / len(past_days)
            if n >= 25 and n > 2.5 * max(avg, 1):
                rows.append((f"{day}-spike-{topic}", day, "themen-spitze", f"Auffällig viele Beiträge: {topic}",
                             f"{n} Beiträge – etwa {n / max(avg, 1):.1f}× so viele wie im 14-Tage-Schnitt.", n,
                             json.dumps({"topics": [topic], "outlets": [], "leanings": {}, "people": [], "articles": []})))
    with _db_lock, db() as con:
        con.execute("DELETE FROM events WHERE day=?", (day,))
        con.executemany("INSERT OR REPLACE INTO events VALUES(?,?,?,?,?,?,?)", rows)


# --------------------------------------------------------------------------- KI-Briefing (optional)
def make_briefing(day, force=False):
    with db() as con:
        r = con.execute("SELECT * FROM briefings WHERE day=?", (day,)).fetchone()
    if r and not force:
        return {"text": r["text"], "model": r["model"], "created": r["created"]}
    try:
        import anthropic
    except ImportError:
        return {"error": "Für das KI-Briefing: `pip install anthropic` und dann `ant auth login` (oder ANTHROPIC_API_KEY setzen)."}
    arts = day_articles(day)
    clusters = build_clusters(day, arts)[:15]
    by_id = {a["id"]: a for a in arts}
    lines = []
    for i, c in enumerate(clusters, 1):
        lines.append(f"## Geschichte {i} – berichtet von {c['outlet_count']} Medien "
                     f"(Spektrum: {', '.join(f'{k}: {v}' for k, v in c['leanings'].items() if v)})")
        for aid in c["articles"][:6]:
            a = by_id[aid]
            lines.append(f"- [{BY_ID[a['outlet']]['name']}, {BY_ID[a['outlet']]['leaning']}] {a['title']} – {a['summary'][:300]}")
    prompt = (f"Hier sind die meistberichteten Nachrichten deutscher Medien vom {day}, gruppiert nach Geschichte.\n\n"
              + "\n".join(lines) +
              "\n\nSchreibe ein sachliches Tagesbriefing auf Deutsch: pro Geschichte eine fett gesetzte Überschrift und "
              "2–3 Sätze, was passiert ist. Wenn sich die Darstellung zwischen Medien unterschiedlicher Richtung "
              "erkennbar unterscheidet, benenne das in einem Satz. Nenne Medien als Quelle in Klammern. "
              "Erfinde nichts, was nicht in den Meldungen steht. Markdown, keine Einleitung.")
    try:
        client = anthropic.Anthropic()
        resp = client.beta.messages.create(
            model="claude-opus-5-5",
            max_tokens=16000,
            output_config={"effort": "medium"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=[{"role": "user", "content": prompt}],
        )
    except anthropic.AuthenticationError:
        return {"error": "Keine gültigen Zugangsdaten – `ant auth login` ausführen oder ANTHROPIC_API_KEY setzen."}
    except anthropic.RateLimitError:
        return {"error": "Rate-Limit erreicht – bitte später erneut versuchen."}
    except anthropic.APIStatusError as e:
        return {"error": f"API-Fehler {e.status_code}: {e.message}"}
    except anthropic.APIConnectionError:
        return {"error": "Keine Verbindung zur Claude-API."}
    if resp.stop_reason == "refusal":
        return {"error": "Die Anfrage wurde abgelehnt."}
    text = "".join(b.text for b in resp.content if b.type == "text").strip()
    now = datetime.now(timezone.utc).isoformat()
    with _db_lock, db() as con:
        con.execute("INSERT OR REPLACE INTO briefings VALUES(?,?,?,?)", (day, text, resp.model, now))
    return {"text": text, "model": resp.model, "created": now}


# --------------------------------------------------------------------------- HTTP
def outlets_payload():
    with db() as con:
        st = {r["outlet"]: dict(r) for r in con.execute("SELECT * FROM feed_status")}
        counts = {r[0]: r[1] for r in con.execute("SELECT outlet, COUNT(*) FROM articles GROUP BY outlet")}
    out = []
    for o in OUTLETS:
        d = dict(o)
        d["status"] = st.get(o["id"], {})
        d["total_articles"] = counts.get(o["id"], 0)
        d["hidden_default"] = o["id"] in DEFAULT_HIDDEN
        out.append(d)
    return {"outlets": out, "leanings": LEANINGS, "excluded": EXCLUDED_INFO, "topics": list(analysis.TOPICS),
            "fetch": _fetch_state}


def month_payload(ym):
    with db() as con:
        rows = con.execute("SELECT day, outlet, topics, people FROM articles WHERE day LIKE ?", (ym + "%",)).fetchall()
        evs = [dict(r) for r in con.execute("SELECT * FROM events WHERE day LIKE ? ORDER BY day, outlets DESC", (ym + "%",))]
    days = defaultdict(lambda: {"count": 0, "topics": Counter(), "leanings": Counter()})
    topics, people, lean = Counter(), Counter(), Counter()
    for r in rows:
        d = days[r["day"]]
        d["count"] += 1
        t = json.loads(r["topics"] or "[]")
        d["topics"].update(t)
        topics.update(t)
        people.update(json.loads(r["people"] or "[]"))
        lv = BY_ID.get(r["outlet"], {}).get("leaning")
        if lv:
            d["leanings"][lv] += 1
            lean[lv] += 1
    for e in evs:
        e["data"] = json.loads(e["data"])
    return {
        "month": ym, "total": len(rows),
        "days": {k: {"count": v["count"], "topics": v["topics"].most_common(3), "leanings": dict(v["leanings"])} for k, v in days.items()},
        "topics": topics.most_common(), "people": people.most_common(25), "leanings": dict(lean), "events": evs,
    }


def get_fulltext(aid):
    """Volltext eines Artikels: aus dem Zwischenspeicher oder frisch von der Originalseite."""
    with db() as con:
        r = con.execute("SELECT paras, error, fetched FROM fulltexts WHERE id=?", (aid,)).fetchone()
        art = con.execute("SELECT link, summary FROM articles WHERE id=?", (aid,)).fetchone()
    if not art:
        return {"error": "Artikel unbekannt"}
    if r and (r["paras"] or datetime.fromisoformat(r["fetched"]) > datetime.now(timezone.utc) - timedelta(hours=1)):
        paras, err = json.loads(r["paras"] or "[]"), r["error"]
    else:
        paras, err = [], None
        try:
            paras = fulltext.fetch(art["link"])
        except Exception as e:
            err = str(e)[:200]
        with db() as con:
            con.execute("INSERT OR REPLACE INTO fulltexts VALUES (?,?,?,?)",
                        (aid, json.dumps(paras, ensure_ascii=False) if paras else "", err,
                         datetime.now(timezone.utc).isoformat()))
    size = sum(len(p) for p in paras if not p.startswith("## "))
    # Nur sinnvoll, wenn der Text deutlich mehr bietet als die Feed-Zusammenfassung
    full = size > max(400, len(art["summary"] or "") * 1.5)
    return {"id": aid, "paras": paras if full else [], "full": full, "chars": size, "error": err}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=STATIC, **kw)

    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        p = u.path
        try:
            if p == "/api/outlets":
                return self._json(outlets_payload())
            if p == "/api/day":
                day = q.get("date") or analysis.berlin_day(datetime.now(timezone.utc))
                arts = day_articles(day)
                return self._json({"date": day, "articles": arts, "clusters": build_clusters(day, arts)})
            if p == "/api/days":
                with db() as con:
                    return self._json([dict(r) for r in con.execute(
                        "SELECT day, COUNT(*) n FROM articles GROUP BY day ORDER BY day DESC LIMIT 400")])
            if p == "/api/month":
                ym = q.get("month") or datetime.now().strftime("%Y-%m")
                return self._json(month_payload(ym))
            if p == "/api/events":
                with db() as con:
                    evs = [dict(r) for r in con.execute("SELECT * FROM events ORDER BY day DESC, outlets DESC LIMIT 300")]
                for e in evs:
                    e["data"] = json.loads(e["data"])
                return self._json(evs)
            if p == "/api/search":
                term = f"%{q.get('q', '').strip()}%"
                with db() as con:
                    rows = [_row(r) for r in con.execute(
                        "SELECT * FROM articles WHERE title LIKE ? OR summary LIKE ? OR people LIKE ? ORDER BY published DESC LIMIT 300",
                        (term, term, term))]
                return self._json(rows)
            if p == "/api/articles":
                ids = [i for i in q.get("ids", "").split(",") if i][:200]
                with db() as con:
                    rows = [_row(r) for r in con.execute(
                        f"SELECT * FROM articles WHERE id IN ({','.join('?' * len(ids))})", ids)] if ids else []
                return self._json(rows)
            if p == "/api/fulltext":
                return self._json(get_fulltext(q.get("id", "")))
            if p == "/api/refresh":
                threading.Thread(target=fetch_all, daemon=True).start()
                return self._json({"ok": True})
            if p == "/api/briefing":
                day = q.get("date") or analysis.berlin_day(datetime.now(timezone.utc))
                if q.get("cached") == "1":
                    with db() as con:
                        r = con.execute("SELECT * FROM briefings WHERE day=?", (day,)).fetchone()
                    return self._json({"text": r["text"], "model": r["model"], "created": r["created"]} if r else {})
                return self._json(make_briefing(day, force=q.get("force") == "1"))
            if p.startswith("/icon/"):
                oid = re.sub(r"[^a-z0-9]", "", p[6:].split(".")[0])
                path = os.path.join(ICONS, oid + ".png")
                if not os.path.exists(path):
                    self.send_error(404)
                    return
                with open(path, "rb") as f:
                    data = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "image/png" if data[:4] == b"\x89PNG" else "image/x-icon")
                self.send_header("Cache-Control", "max-age=86400")
                self.end_headers()
                self.wfile.write(data)
                return
        except Exception as e:
            return self._json({"error": str(e)}, 500)
        return super().do_GET()


def main():
    init_db()
    threading.Thread(target=ensure_icons, daemon=True).start()
    threading.Thread(target=fetch_loop, daemon=True).start()
    ThreadingHTTPServer.allow_reuse_address = False  # unter Windows sonst doppelte Belegung des Ports möglich
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"Nachrichtenkompass läuft auf http://localhost:{PORT}  (Strg+C zum Beenden)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
