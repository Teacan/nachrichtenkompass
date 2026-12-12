"""Volltext eines Artikels von der Originalseite auslesen (wie die Leseansicht eines Browsers).

Reihenfolge: 1) strukturierte Daten (JSON-LD "articleBody"), 2) Absätze im <article>-Bereich,
3) alle längeren Absätze der Seite. Bezahlartikel liefern nur den frei sichtbaren Teil.
"""
import html
import http.cookiejar
import json
import re
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"

_BOILER = re.compile(
    r"(cookie|newsletter|abonn|anmelden|registrier|javascript|werbung|datenschutz|alle rechte|copyright|"
    r"jetzt lesen|zum artikel|mehr zum thema|lesen sie auch|folgen sie|teilen sie|weiterlesen|"
    r"unterstützen sie|spenden sie|paypal|banküberweisung|hier klicken|©|fehler entdeckt|app installieren|newskanal|netiquette|digital-abo|recaptcha|drücke die|antworten$|kommentar|uns fehlen noch|jetzt live|themen, die andere|e-mail-adresse|browser für die nächste|audio:|video:|sendung\.|mehr dazu im video|unangepasst und kritisch|unterstützen|paket\s*inkl|für den betrieb der seite|marketingzwecke|benutzerkonto|hinweis zu diesem thema|"
    r"hier mehr erfahren|verfügbar bis|anonymisiert gespeichert|wieder läuft)", re.I)


def _text(s):
    s = re.sub(r"<(script|style|figure|figcaption|aside|nav|footer|button|form)[^>]*>.*?</\1>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def _jsonld_body(page):
    best = ""
    for m in re.finditer(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', page, re.S | re.I):
        try:
            data = json.loads(m.group(1).strip())
        except Exception:
            continue
        stack = [data]
        while stack:
            d = stack.pop()
            if isinstance(d, list):
                stack.extend(d)
            elif isinstance(d, dict):
                b = d.get("articleBody")
                if isinstance(b, str) and len(b) > len(best):
                    best = b
                stack.extend(v for v in d.values() if isinstance(v, (dict, list)))
    best = html.unescape(re.sub(r"<[^>]+>", " ", best))
    best = re.sub(r"[ \t\u00a0\u2004]+", " ", best)
    paras = [p.strip() for p in re.split(r"\n\s*\n|\n|(?<=[.!?“\"])\s{2,}", best) if p.strip()]
    return paras


def _paragraphs(chunk):
    chunk = re.sub(r"<(section|div|ol|ul)[^>]*(comment|respond|disqus|newsletter|donat|spende|related|recommend)[^>]*>.*?</\1>", " ", chunk, flags=re.S | re.I)
    out = []
    for m in re.finditer(r"<(p|h2|h3|li)(\s[^>]*)?>(.*?)</\1>", chunk, re.S | re.I):
        tag, attrs, inner = m.group(1).lower(), (m.group(2) or "").lower(), m.group(3)
        if re.search(r"(caption|copyright|credit|teaser|related|newsletter|author-bio|social|share|footer|meta)", attrs):
            continue
        t = _text(inner)
        if tag == "li" and len(t) < 60:
            continue
        if tag in ("h2", "h3"):
            if 3 < len(t) < 140:
                out.append("## " + t)
            continue
        if len(t) >= 40 and not _BOILER.search(t[:200]):
            out.append(t)
    # führende Zwischenüberschriften (meist Navigation) weg, leere Überschriften und Dubletten raus
    while out and out[0].startswith("## "):
        out.pop(0)
    clean, seen = [], set()
    for i, p in enumerate(out):
        if p in seen:
            continue
        if p.startswith("## ") and (i + 1 >= len(out) or out[i + 1].startswith("## ")):
            continue
        seen.add(p)
        clean.append(p)
    return clean


def _chunk(paras):
    """Sehr lange Blöcke ohne Absätze in Abschnitte zu je ~3 Sätzen teilen."""
    out = []
    for p in paras:
        if len(p) < 900 or p.startswith("## "):
            out.append(p)
            continue
        sents = re.split(r"(?<=[.!?“\"])\s+(?=[A-ZÄÖÜ„\"])", p)
        buf = ""
        for s in sents:
            buf = f"{buf} {s}".strip()
            if len(buf) > 380:
                out.append(buf)
                buf = ""
        if buf:
            out.append(buf)
    return out


def _size(ps):
    return sum(len(p) for p in ps if not p.startswith("## "))


def _trim(ps):
    """Kurze Bildunterschriften/Teaser ohne Satzende am Anfang entfernen."""
    while ps and len(ps[0]) < 110 and not re.search(r"[.!?“\"»«)]$", ps[0]):
        ps = ps[1:]
    return ps


def extract(page):
    return _trim(_extract(page))


def _extract(page):
    body = _jsonld_body(page)
    articles = re.findall(r"<article[\s>].*?</article>", page, re.S | re.I)
    candidates = [_paragraphs(a) for a in articles]
    candidates.append(_paragraphs(re.sub(r"<(header|footer|nav|aside)[\s>].*?</\1>", " ", page, flags=re.S | re.I)))
    best = max(candidates, key=_size, default=[])
    # HTML-Absätze bevorzugen (sauber gegliedert), wenn sie den Großteil des Textes abdecken
    if _size(best) >= 0.7 * _size(body) and _size(best) > 300:
        return best
    return _chunk(body) if _size(body) > _size(best) else best


def fetch(link, timeout=15):
    link = urllib.parse.quote(link, safe=":/?#[]@!$&'()*+,;=%~")
    req = urllib.request.Request(link, headers={"User-Agent": UA, "Accept": "text/html", "Accept-Language": "de-DE,de;q=0.9"})
    # eigener Cookie-Speicher: manche Seiten leiten erst nach Setzen eines Cookies weiter
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    with opener.open(req, timeout=timeout) as r:
        raw = r.read(3_000_000)
        charset = r.headers.get_content_charset() or "utf-8"
    page = raw.decode(charset, "replace")
    return extract(page)
