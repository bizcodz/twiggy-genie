# Twiggy Genie

A food ordering project for the Twiggy Genie challenge. The goal is to let a web assistant and external MCP clients use the same commerce tools.

## Day 1 · Backend setup

This first checkpoint runs a FastAPI application and checks connectivity to PostgreSQL. It does not create tables, load the catalogue or implement ordering yet.

## Start on Windows

Install Python 3.12. Open PowerShell in the repository root and run these commands.

```powershell
Set-Location backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Copy the example only on first setup. If you already have a local .env, keep it. The commands run the virtual environment's Python directly, so no activation script is needed.

Open [the API health check](http://127.0.0.1:8000/health) and expect `{"status":"ok"}`. The [interactive docs](http://127.0.0.1:8000/docs) list both routes.

## Connect PostgreSQL

1. Use a local PostgreSQL database or a development database in Neon.
2. In `backend/.env`, set `DATABASE_URL` to your PostgreSQL connection string. Keep any SSL settings from the provider. For example, use the format `DATABASE_URL=postgresql://USER:PASSWORD@HOST/DATABASE?sslmode=require` for a hosted database.
3. Stop the server with Ctrl+C and run the Uvicorn command again from the backend directory.
4. Open [the database health check](http://127.0.0.1:8000/health/db). A working connection returns `{"database":"connected"}`. A missing or unreachable database returns HTTP 503.

Keep the actual connection string in your local .env. Only the empty .env.example belongs in Git.

## How the two checks work

- `backend/app/main.py` defines the public routes. The first check answers as soon as the app is running.
- `backend/app/database.py` loads the database URL, reuses a SQLAlchemy engine and runs `SELECT 1` through Psycopg. That query tests a live connection without requiring tables.

## AI usage log

23 December 2026 · OpenAI Codex helped select the stack, wrote this starter and checked the HTTP routes with a temporary PostgreSQL 16 instance. The checks included missing and unreachable database configurations.
