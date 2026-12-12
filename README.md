# Nachrichtenkompass

Lokale Nachrichten-App: sammelt alle 10 Minuten die RSS-Feeds von 39 deutschen Medienhäusern
(groß und klein, von links bis rechts), gruppiert Beiträge zu Geschichten und ordnet sie politisch ein.

## Starten
Doppelklick auf `start.bat` – oder:

```powershell
python server.py
```

Dann http://localhost:8777 öffnen. Es wird nur Python (3.10+) gebraucht, keine weiteren Pakete.

## Funktionen
- **Tagesüberblick** – die wichtigsten Geschichten des Tages, sortiert danach, wie viele Medien berichten,
  mit Spektrum-Balken (links → rechts), Logos aller berichtenden Medien, Erstmeldung, Themen und Personen.
- **Alle Beiträge** – chronologisch, mit Logo, Datum und Uhrzeit, Teaser, Personen, Link zur Originalquelle.
- **Monatsrückblick** – Kalender-Heatmap, Themen-Ranking, Personen des Monats, große Ereignisse.
- **Besondere Ereignisse** – Geschichten mit ≥ 8 Medien (⚡ ab 12) und auffällige Themen-Ausschläge.
- **Medien & Quellen** – Profil je Medium (Eigentümer, Finanzierung, Aufsicht, Impressum), ein-/ausblendbar.
- **Quellenprüfung** je Beitrag – Medienprofil, wie viele unabhängige Häuser dieselbe Geschichte bestätigen,
  Erstmeldung, Links zu CORRECTIV, ARD-faktenfinder, dpa-Faktencheck, Google Fact Check Explorer, Presserat.
- **Filter** – politische Themen, Richtung, nur kleine Medien, Volltextsuche, Klick auf Person/Thema.

## Optional: KI-Tagesbriefing
```powershell
pip install anthropic
```
Dann einmal `ant auth login` (oder die Umgebungsvariable `ANTHROPIC_API_KEY` setzen).
Das Briefing nutzt Claude Opus 5.5 und kostet pro Erstellung ein paar Cent API-Guthaben.

## Hinweise
- Die Einordnung gilt pro Medium (Blattlinie), nicht pro Artikel.
- Themen und Personen werden per Stichwortliste erkannt (`analysis.py`), Medien stehen in `outlets.py`.
- Daten liegen in `data/news.db`. Der Monatsrückblick füllt sich, solange die App läuft.

## Automatik über GitHub

- **Nachrichten** (`.github/workflows/news.yml`): GitHub ruft alle 30 Minuten die Feeds ab, baut die
  Online-Version und lädt sie zu Cloudflare Pages hoch. Der Verlauf liegt komprimiert im Branch `data`
  (ohne Volltexte). Benötigte Secrets: `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`.
- **Android-App** (`.github/workflows/android.yml`): Bei jeder Änderung im Ordner `android/` wird eine
  signierte APK gebaut und als Release veröffentlicht. Die App sucht beim Start nach neueren Releases.
  Benötigte Secrets: `ANDROID_KEYSTORE_BASE64`, `ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS`, `ANDROID_KEY_PASSWORD`.
- Hinweis: GitHub pausiert zeitgesteuerte Abläufe in Projekten ohne Änderungen nach 60 Tagen und schickt
  vorher eine E-Mail – ein Klick auf „Enable workflow“ unter *Actions* reicht dann.

## Online-Version (Cloudflare Pages)

Die App liegt zusätzlich als statische Seite unter **https://nachrichtenkompass.pages.dev**.

Cloudflare Pages liefert nur fertige Dateien aus, deshalb schreibt `build_static.py` alle Daten vorab als
JSON-Dateien in den Ordner `dist/` und lädt ihn mit Wrangler hoch:

- `online_aktualisieren.bat` (Doppelklick) oder `python build_static.py --deploy`: Feeds abrufen, bauen, hochladen
- `python build_static.py --no-fetch`: nur aus der vorhandenen Datenbank bauen (ohne Hochladen)

Die Online-Seite aktualisiert sich **nicht von selbst**: Sie zeigt den Stand des letzten Hochladens („Stand: …“ unten links).
Unterschiede zur lokalen Version: kein „Jetzt abrufen“ (der Button lädt nur neu), die Suche umfasst die letzten
10 Tage, und das KI-Briefing wird nur angezeigt, wenn es vorher lokal erstellt wurde.
