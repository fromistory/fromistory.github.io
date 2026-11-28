@echo off
cd /d "%~dp0"
set PYTHONPATH=%CD%
.venv\Scripts\python.exe new_scrape\twitter_scrape_new.py
pause