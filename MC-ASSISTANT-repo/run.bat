@echo off
if not exist .venv ( python -m venv .venv )
call .venv\Scripts\activate
pip install -r backend\requirements.txt
start http://localhost:8000
uvicorn backend.app.main:app --port 8000
