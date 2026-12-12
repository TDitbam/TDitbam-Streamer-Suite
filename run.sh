#!/bin/bash
# TDitbam Streamer Suite - Unified Run Script (Linux)

cd "$(dirname "$0")"

# Prefer the project virtual environment; arguments are passed through
# (for example ./run.sh --legacy-ui).
PY=python3
[ -x ".venv/bin/python" ] && PY=".venv/bin/python"

# 1. Try to run the application first
"$PY" main.py "$@"

# 2. If it fails, identify the cause
if [ $? -ne 0 ]; then
    echo ""
    echo "[!] Application failed or Python3 is missing. Diagnosing..."
    
    if ! command -v python3 &> /dev/null; then
        echo "[!] Python3 not found. Installing via apt..."
        if command -v apt &> /dev/null; then
            sudo apt update && sudo apt install -y python3 python3-pip
            echo "[*] Python3 installed. Retrying..."
            "$PY" main.py "$@"
        else
            echo "[!] Package manager 'apt' not found. Please install python3 manually."
        fi
    else
        # Python3 exists, so check for missing libraries
        if [ -f "requirements.txt" ]; then
            echo "[!] Missing libraries detected. Installing requirements..."
            "$PY" -m pip install -r requirements.txt
            
            echo "[*] Retrying application..."
            "$PY" main.py "$@"
        else
            echo "[!] requirements.txt not found. Cannot auto-install libraries."
        fi
    fi
fi
