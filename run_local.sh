#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python -m pip install -r backend/requirements.txt
cd backend
python -m uvicorn app.local_dev:app --host 127.0.0.1 --port 8080
