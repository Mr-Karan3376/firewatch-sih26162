@echo off
cd /d "%~dp0"

if not exist ".venv" (
    echo Creating Python virtual environment...
    py -m venv .venv 2>nul || python -m venv .venv
)

call .venv\Scripts\activate.bat
echo Installing dependencies...
pip install -r requirements.txt

echo.
echo Starting FireWatch AI (SIH26162 v2.0) at http://127.0.0.1:8000 ...
start "" http://127.0.0.1:8000
uvicorn backend.main:app --host 127.0.0.1 --port 8000
pause
