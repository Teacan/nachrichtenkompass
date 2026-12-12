@echo off
rem Nachrichten abrufen, statische Seite bauen und zu Cloudflare Pages hochladen
cd /d "%~dp0"
set WRANGLER_HIDE_BANNER=true
python -u build_static.py --deploy
