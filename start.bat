@echo off
title AgenticOCR – 100%% Local AI

echo =====================================================
echo   AgenticOCR  -  Fully Local Document AI
echo   No API keys. No internet. All on your machine.
echo =====================================================
echo.
echo  Python recommended: 3.10.x  (https://python.org)
echo  Ollama required:             (https://ollama.com)
echo.

REM ── Python check ──────────────────────────────────────────────────────
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python not found.
    echo         Install Python 3.10.11 from https://www.python.org/downloads/release/python-31011/
    echo         Tick "Add Python to PATH" during install.
    pause & exit /b 1
)

REM ── Ollama check ──────────────────────────────────────────────────────
ollama --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [WARN]  Ollama not found. AI chat and region analysis need it.
    echo         Download from: https://ollama.com/download
    echo         After install, run this script again.
    echo.
    echo         Then pull models with:
    echo           ollama pull llava
    echo           ollama pull llama3.2
    echo.
    pause
)

REM ── Virtual environment ────────────────────────────────────────────────
if not exist "venv\Scripts\activate" (
    echo [*] Creating virtual environment ^(Python 3.10 recommended^) ...
    python -m venv venv
)

call venv\Scripts\activate

REM ── Dependencies ──────────────────────────────────────────────────────
echo.
echo [*] Installing dependencies  ^(first run may take 5-10 minutes^) ...
pip install --upgrade pip -q
pip install -r requirements.txt -q

REM ── Folders ───────────────────────────────────────────────────────────
if not exist "uploads"   mkdir uploads
if not exist "results"   mkdir results

echo.
echo =====================================================
echo  [OK]  All set!
echo.
echo  Make sure Ollama is running in background, then:
echo    ollama pull llava        ^(vision model, ~4 GB^)
echo    ollama pull llama3.2     ^(text model,  ~2 GB^)
echo =====================================================
echo.
echo [*] Starting Flask at http://localhost:5000  ...
echo     Press Ctrl+C to stop.
echo.

python app.py
pause
