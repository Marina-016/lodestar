@echo off
setlocal
cd /d "%~dp0.." || exit /b 1
set "PYTHONUTF8=1"
if exist ".venv\Scripts\python.exe" goto check
echo Lodestar requires Python 3.10 or later.
python -c "import sys; sys.exit(sys.version_info < (3,10))" || goto failed
python -m venv .venv || goto failed
:check
".venv\Scripts\python.exe" -c "import anthropic, requests, bs4, dotenv, docx, pymupdf" >nul 2>&1
if not errorlevel 1 goto ready
echo Installing Lodestar dependencies in .venv ...
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto failed
:ready
".venv\Scripts\python.exe" -m lodestar.web.desktop %*
if errorlevel 1 goto failed
exit /b 0
:failed
echo Could not start Lodestar. Check Python, pip and README.md.
pause
exit /b 1
