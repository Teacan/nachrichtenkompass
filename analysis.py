"""Themen-Erkennung, Personen-Erkennung und Story-Clustering (ohne externe Bibliotheken)."""
import math
import re
from collections import Counter
from datetime import datetime, timedelta, timezone

# --------------------------------------------------------------------------- Zeit
def _last_sunday(year, month):
    d = datetime(year, month + 1, 1, tzinfo=timezone.utc) - timedelta(days=1) if month < 12 \
        else datetime(year, 12, 31, tzinfo=timezone.utc)
    return d - timedelta(days=(d.weekday() + 1) % 7)


def to_berlin(dt_utc: datetime) -> datetime:
    """UTC -> deutsche Ortszeit (MEZ/MESZ), ohne tzdata-Abhängigkeit."""
    y = dt_utc.year
    start = _last_sunday(y, 3).replace(hour=1)
    end = _last_sunday(y, 10).replace(hour=1)
    offset = 2 if start <= dt_utc < end else 1
    return (dt_utc + timedelta(hours=offset)).replace(tzinfo=None)


def berlin_day(dt_utc: datetime) -> str:
    return to_berlin(dt_utc).strftime("%Y-%m-%d")


# --------------------------------------------------------------------------- Themen
# Jeder Eintrag: Wortanfänge (Regex), die am Wortbeginn stehen müssen.
TOPICS = {
    "Migration & Asyl": ["migra", "asyl", "flücht", "geflücht", "abschieb", "einwander", "zuwander",
                         "grenzkontroll", "zurückweis", "einbürger", "staatsbürgerschaft", "integration"],
    "Klima & Umwelt": ["klima", "co2", "emission", "erderwärm", "umweltschutz", "artenschutz", "artensterben",
                       "hitzewelle", "dürre", "hochwasser", "überschwemm", "waldbr", "naturschutz", "cop\\d"],
    "Energie": ["energie", "strompreis", "stromnetz", "gaspreis", "gasversorg", "erdgas", "heizungsgesetz",
                "atomkraft", "kernkraft", "windkraft", "windpark", "solar", "photovolt", "wasserstoff", "kohleaus"],
    "Wirtschaft & Finanzen": ["wirtschaft", "konjunktur", "inflation", "haushalt", "schuldenbremse", "staatsschuld",
                              "steuer(?!ung)", "rezession", "industrie", "export", "zoll", "zölle", "insolvenz", "ezb\\b",
                              "leitzins", "dax\\b", "bip\\b", "arbeitslos", "stellenabbau", "sondervermögen"],
    "Arbeit & Soziales": ["rente", "renten", "bürgergeld", "grundsicherung", "mindestlohn", "sozialstaat",
                          "sozialleist", "armut", "tarif", "gewerkschaft", "streik", "warnstreik", "kindergeld",
                          "elterngeld", "wohngeld", "sozialversicherung"],
    "Wohnen & Mieten": ["miete", "mieten", "mieter", "wohnungsbau", "wohnungsnot", "mietpreis", "wohnraum"],
    "Gesundheit & Pflege": ["gesundheit", "krankenhaus", "kliniken", "krankenkass", "ärzt", "pflege", "pandemie",
                            "impf", "medikament", "apothek", "krankenversicher"],
    "Bildung & Forschung": ["schule", "schüler", "bildung", "kita", "universität", "hochschul", "studier",
                            "lehrer", "forschung", "bafög", "pisa"],
    "Sicherheit & Verteidigung": ["bundeswehr", "wehrpflicht", "wehrdienst", "nato", "rüstung", "verteidigung",
                                  "militär", "soldat", "drohne", "aufrüst", "waffenliefer", "taurus"],
    "Ukraine & Russland": ["ukrain", "russland", "russisch", "kiew", "kyjiw", "moskau", "putin", "selenskyj",
                           "kreml", "waffenstillstand"],
    "Nahost": ["israel", "gaza", "hamas", "westjordan", "iran", "libanon", "hisbollah", "syrien", "palästin",
               "nahost", "netanjahu", "huthi"],
    "USA & Weltpolitik": ["usa\\b", "us-", "trump", "washington", "weißes haus", "weißen haus", "china", "peking",
                          "vereinte nationen", "uno\\b", "g7\\b", "g20\\b"],
    "EU & Europa": ["eu\\b", "eu-", "europäische union", "brüssel", "eu-kommission", "europaparlament",
                    "europäischen parlament", "von der leyen", "europawahl"],
    "Demokratie & Extremismus": ["rechtsextrem", "linksextrem", "extremis", "verfassungsschutz", "afd-verbot",
                                 "verbotsverfahren", "demokratie", "antisemit", "rassis", "demonstr", "protest",
                                 "reichsbürger", "islamis", "verfassungsfeind"],
    "Parteien & Wahlen": ["wahl", "wahlen", "bundestagswahl", "landtagswahl", "kommunalwahl", "wahlkampf", "umfrage",
                          "koalition", "cdu", "csu", "spd", "grüne", "grünen", "afd", "linke", "linken", "bsw", "fdp",
                          "bundestag", "landtag", "kanzler", "bundesregierung", "regierung", "minister",
                          "ministerpräsident", "opposition", "misstrauens", "vertrauensfrage"],
    "Justiz & Recht": ["gericht", "urteil", "bundesverfassungsgericht", "verfassungsgericht", "karlsruhe",
                       "staatsanwalt", "anklage", "prozess", "gesetzentwurf", "gesetz", "bundesgerichtshof"],
    "Digitales & Medien": ["digital", "ki\\b", "ki-", "künstliche intelligenz", "datenschutz", "internet", "plattform",
                           "social media", "soziale medien", "cyber", "überwach", "pressefreiheit", "desinformation",
                           "tiktok", "chatbot", "algorithm"],
    "Verkehr & Mobilität": ["bahn", "deutsche bahn", "verkehr", "deutschlandticket", "autobahn", "flughafen",
                            "verbrenner", "elektroauto", "e-auto", "tempolimit", "autoindustrie"],
    "Gleichstellung & Gesellschaft": ["gleichstell", "gleichberecht", "frauenrecht", "femizid", "gender", "queer",
                                      "lgbt", "diskriminier", "abtreibung", "schwangerschaftsabbr", "paragraf 218",
                                      "inklusion"],
    "Kriminalität & Innere Sicherheit": ["anschlag", "terror", "messerangriff", "mord", "polizei", "festnahme",
                                         "festgenommen", "ermittl", "razzia", "innere sicherheit"],
}
_TOPIC_RX = {t: re.compile(r"(?<![\w-])(?:" + "|".join(p for p in pats) + r")", re.IGNORECASE)
             for t, pats in TOPICS.items()}


_SPORT_RX = re.compile(r"(?<![\w-])(?:fußball|bundesliga|champions league|grand prix|grand-prix|olympi|weltcup|"
                       r"eiskunstlauf|biathlon|formel 1|handball|basketball|tennis|trainer|torwart|nationalspieler|"
                       r"nationalmannschaft|dfb|fc bayern|bvb|tor des|spieltag|transfer)", re.IGNORECASE)


def detect_topics(text: str):
    if _SPORT_RX.search(text):
        return []  # Sport/Vermischtes zählt nicht als politisches Thema
    found = []
    for topic, rx in _TOPIC_RX.items():
        hits = rx.findall(text)
        if hits:
            found.append((topic, len(hits)))
    found.sort(key=lambda x: -x[1])
    return [t for t, _ in found[:4]]


# --------------------------------------------------------------------------- Personen
KNOWN_PEOPLE = {
    # Bundesregierung & Verfassungsorgane
    "Friedrich Merz": ["Merz"], "Lars Klingbeil": ["Klingbeil"], "Alexander Dobrindt": ["Dobrindt"],
    "Johann Wadephul": ["Wadephul"], "Boris Pistorius": ["Pistorius"], "Katherina Reiche": ["Reiche"],
    "Bärbel Bas": [], "Stefanie Hubig": ["Hubig"], "Nina Warken": ["Warken"], "Karin Prien": ["Prien"],
    "Patrick Schnieder": ["Schnieder"], "Carsten Schneider": [], "Karsten Wildberger": ["Wildberger"],
    "Alois Rainer": [], "Reem Alabali-Radovan": ["Alabali-Radovan"], "Verena Hubertz": ["Hubertz"],
    "Thorsten Frei": [], "Wolfram Weimer": ["Weimer"], "Frank-Walter Steinmeier": ["Steinmeier"],
    "Julia Klöckner": ["Klöckner"],
    # Parteien
    "Markus Söder": ["Söder"], "Jens Spahn": ["Spahn"], "Matthias Miersch": ["Miersch"],
    "Carsten Linnemann": ["Linnemann"], "Hendrik Wüst": ["Wüst"], "Daniel Günther": [],
    "Michael Kretschmer": ["Kretschmer"], "Dietmar Woidke": ["Woidke"], "Manuela Schwesig": ["Schwesig"],
    "Kai Wegner": [], "Boris Rhein": [], "Saskia Esken": ["Esken"], "Olaf Scholz": ["Scholz"],
    "Robert Habeck": ["Habeck"], "Annalena Baerbock": ["Baerbock"], "Katharina Dröge": ["Dröge"],
    "Britta Haßelmann": ["Haßelmann"], "Felix Banaszak": ["Banaszak"], "Franziska Brantner": ["Brantner"],
    "Cem Özdemir": ["Özdemir"], "Heidi Reichinnek": ["Reichinnek"], "Jan van Aken": ["van Aken"],
    "Ines Schwerdtner": ["Schwerdtner"], "Sahra Wagenknecht": ["Wagenknecht"], "Christian Lindner": ["Lindner"],
    "Christian Dürr": [], "Alice Weidel": ["Weidel"], "Tino Chrupalla": ["Chrupalla"], "Björn Höcke": ["Höcke"],
    "Bodo Ramelow": ["Ramelow"], "Winfried Kretschmann": ["Kretschmann"], "Angela Merkel": ["Merkel"],
    # International
    "Donald Trump": ["Trump"], "JD Vance": ["Vance"], "Marco Rubio": ["Rubio"], "Wladimir Putin": ["Putin"],
    "Wolodymyr Selenskyj": ["Selenskyj"], "Emmanuel Macron": ["Macron"], "Keir Starmer": ["Starmer"],
    "Ursula von der Leyen": ["von der Leyen"], "Kaja Kallas": ["Kallas"], "António Costa": [],
    "Benjamin Netanjahu": ["Netanjahu"], "Xi Jinping": ["Xi"], "Recep Tayyip Erdoğan": ["Erdoğan", "Erdogan"],
    "Giorgia Meloni": ["Meloni"], "Viktor Orbán": ["Orbán", "Orban"], "Donald Tusk": ["Tusk"],
    "Pedro Sánchez": [], "Mark Rutte": ["Rutte"], "António Guterres": ["Guterres"],
    "Christine Lagarde": ["Lagarde"], "Elon Musk": ["Musk"], "Papst Leo XIV.": ["Papst Leo"],
    "Mahmud Abbas": [], "Ali Chamenei": ["Chamenei"], "Narendra Modi": ["Modi"], "Lula da Silva": ["Lula"],
}
_PEOPLE_RX = []
for full, aliases in KNOWN_PEOPLE.items():
    names = [full] + aliases
    _PEOPLE_RX.append((full, re.compile(r"(?<![\wÄÖÜäöüß])(?:" + "|".join(re.escape(n) for n in names) +
                                        r")(?![\wÄÖÜäöüß])")))

FIRST_NAMES = set("""Anna Andrea Andreas Alexander Alexandra Anja Annette Armin Axel Barbara Bernd Birgit Björn Boris
Carsten Christian Christina Christine Christoph Claudia Daniel Daniela David Dieter Dirk Elke Emilia Eva Felix Florian
Frank Franziska Friedrich Gabriele Georg Gerhard Hans Heike Heiko Heinz Helmut Hendrik Henning Hubertus Ines Jan Jana
Jens Joachim Johann Johannes Jonas Jörg Julia Julian Jürgen Karin Karl Katarina Katharina Katja Kerstin Kevin Klaus
Lars Laura Lea Lena Lisa Lukas Manuela Marco Marcel Maria Marie Mario Markus Martin Martina Matthias Max Maximilian
Michael Michaela Monika Nadine Nancy Nicole Niklas Nils Nina Olaf Oliver Pascal Patrick Paul Peter Petra Philipp Ralf
Ralph Renate Ricarda Robert Roland Rolf Sabine Sahra Sandra Sarah Sascha Sebastian Silke Simon Simone Sophie Stefan
Stefanie Steffen Stephan Susanne Svenja Thomas Thorsten Tim Tobias Torsten Ulrich Ursula Uwe Volker Walter Werner
Wolfgang Yvonne Joe Kamala Elon Emmanuel Keir Olaf Giorgia Viktor Mark Rishi Justin Benjamin Wladimir Alexej Julija
Sergej Dmitri Recep Ali Mohammed Ahmed Fatima Ayşe Mehmet Cem Aydan Serap Reem""".split())
_NAME_RX = re.compile(r"\b([A-ZÄÖÜ][a-zäöüßé]+)\s+((?:von\s+der\s+|van\s+|de\s+)?[A-ZÄÖÜ][a-zäöüßé]+(?:-[A-ZÄÖÜ][a-zäöüß]+)?)\b")
_NOT_SURNAME = set("Der Die Das Und Ein Eine Am Im In Bei Mit Von Zum Zur Nach Vor Für Auf".split())


def detect_people(text: str):
    found = Counter()
    for full, rx in _PEOPLE_RX:
        n = len(rx.findall(text))
        if n:
            found[full] += n
    known_last = {f.split()[-1] for f in found}
    for first, last in _NAME_RX.findall(text):
        if first in FIRST_NAMES and last not in _NOT_SURNAME and last.split()[-1] not in known_last:
            found[f"{first} {last}"] += 1
    return [p for p, _ in found.most_common(6)]


# --------------------------------------------------------------------------- Clustering
STOP = set("""aber alle allem allen aller alles als also am an ander andere anderen auch auf aus bei beim bin bis
bisher bleibt da dabei dafür damit dann darf darum das dass daß dem den denen der deren des deshalb dessen die dies
diese diesem diesen dieser dieses doch dort durch ein eine einem einen einer eines einige er es etwa euch für gegen
gibt hat hatte haben habe hier hin hinter ich ihr ihre ihren im in ins ist ja jahr jahre jahren jetzt kann kein keine
mehr mit muss nach neue neuen nicht noch nun nur ob oder ohne schon sei seien seit sich sie sind so soll sollen sowie
über um und uns unter viel vom von vor war waren was weil weiter weitere wenn wer werden wie wieder will wir wird
wurde wurden zu zum zur zwei drei mehr laut heute gestern morgen sagt sagte neues erste ersten sollte könnte kommt
geht macht immer bereits rund prozent millionen milliarden euro newsblog liveblog live ticker news überblick video
podcast kommentar meinung analyse interview""".split())


def _stem(w):
    for suf in ("ungen", "ung", "en", "er", "es", "e", "n", "s"):
        if len(w) > len(suf) + 4 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def tokens(text):
    out = []
    for w in re.findall(r"[A-Za-zÄÖÜäöüß][A-Za-zÄÖÜäöüß\-]{2,}", text):
        lw = w.lower()
        if lw in STOP or len(lw) < 4:
            continue
        out.append(_stem(lw))
    return out


def cluster_articles(articles, threshold=0.30):
    """Gruppiert Artikel eines Tages zu Geschichten. articles: Liste von dicts mit id, title, summary, outlet.
    Rückgabe: Liste von Clustern (Listen von Artikel-Indizes)."""
    docs = []
    df = Counter()
    for a in articles:
        tk = tokens(a["title"] + " " + a["title"] + " " + (a.get("summary") or "")[:400])
        c = Counter(tk)
        docs.append(c)
        df.update(c.keys())
    n = max(len(docs), 1)
    vecs = []
    for c in docs:
        v = {t: (1 + math.log(f)) * math.log(n / df[t]) for t, f in c.items() if df[t] > 1 and df[t] < n * 0.2}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        vecs.append({t: x / norm for t, x in v.items()})

    clusters = []  # dict(members=[idx], centroid={})
    order = sorted(range(len(articles)), key=lambda i: articles[i].get("published", ""))
    for i in order:
        v = vecs[i]
        if not v:
            clusters.append({"members": [i], "centroid": {}})
            continue
        best, best_s = None, 0.0
        for cl in clusters:
            cen = cl["centroid"]
            if not cen:
                continue
            s = sum(x * cen.get(t, 0.0) for t, x in v.items())
            if s > best_s:
                best, best_s = cl, s
        if best is not None and best_s >= threshold:
            best["members"].append(i)
            k = len(best["members"])
            cen = best["centroid"]
            for t in set(cen) | set(v):
                cen[t] = cen.get(t, 0.0) * (k - 1) / k + v.get(t, 0.0) / k
            nrm = math.sqrt(sum(x * x for x in cen.values())) or 1.0
            best["centroid"] = {t: x / nrm for t, x in cen.items() if x / nrm > 0.02}
        else:
            clusters.append({"members": [i], "centroid": dict(v)})
    return [cl["members"] for cl in clusters]
