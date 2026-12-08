@echo off
REM One-time setup: Python packages for the backend, npm packages for the frontend.
cd /d "%~dp0backend"
if not exist .venv python -m venv .venv
call .venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
if not exist .env copy .env.example .env
cd /d "%~dp0frontend"
call npm install
echo.
echo Setup done. Edit backend\.env (MYSQL_PASSWORD) if you use MySQL, then run start.bat
pause
