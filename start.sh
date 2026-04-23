#!/usr/bin/env bash
set -e

echo "============================================"
echo "  AgenticOCR - Intelligent Document AI"
echo "============================================"

# Check Python
if ! command -v python3 &>/dev/null; then
    echo "[ERROR] python3 not found. Please install Python 3.10+."
    exit 1
fi

# .env check
if [ ! -f ".env" ]; then
    cp .env.example .env
    echo "[!] .env created from .env.example – please add your GOOGLE_API_KEY, then re-run."
    exit 1
fi

# Virtual environment
if [ ! -d "venv" ]; then
    echo "[*] Creating virtual environment …"
    python3 -m venv venv
fi

source venv/bin/activate

echo "[*] Installing dependencies …"
pip install --upgrade pip -q
pip install -r requirements.txt -q

mkdir -p uploads results

echo ""
echo "[OK] Ready. Starting server at http://localhost:5000"
echo ""
python app.py
