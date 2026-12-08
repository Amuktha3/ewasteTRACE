@echo off
REM Starts the API (port 8000) and the UI (port 5173) in two windows, then opens the browser.
start "E-WasteTrace API" cmd /k "cd /d "%~dp0backend" && call .venv\Scripts\activate && uvicorn app.main:app --reload"
start "E-WasteTrace UI" cmd /k "cd /d "%~dp0frontend" && npm run dev"
timeout /t 8 >nul
start http://localhost:5173
