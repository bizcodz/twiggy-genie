# Twiggy Genie

A food ordering project for the Twiggy Genie challenge. The goal is to let a web assistant and external MCP clients use the same commerce tools.

## Phase 3 · Authentication and catalogue

FastAPI serves health checks, signup, login, logout, profiles, evaluation tokens, restaurant search and menus. The database schema includes carts and orders. Their APIs, the MCP server and the web agent are still in development.

## Start on Windows

Install Python 3.13. Open PowerShell in the repository root and run these commands.

```powershell
Set-Location backend
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Use a dedicated development PostgreSQL database. Set `DATABASE_URL` in `backend/.env` and preserve the SSL settings from your provider. Keep this file private.

Download and extract the [v1 dataset](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip). Set `$dataset` to the directory containing `restaurants.json` and `dishes.json`. The first seed command validates the files. The second inserts new rows and updates changed ones.

```powershell
$dataset = "C:\projects\twiggy_genie_v1"
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m app.scripts.seed_dataset "$dataset"
.\.venv\Scripts\python.exe -m app.scripts.seed_dataset "$dataset" --apply
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8001
```

Open [Swagger UI](http://127.0.0.1:8001/docs). Check [app health](http://127.0.0.1:8001/health) and [database connectivity](http://127.0.0.1:8001/health/db).

## Try a search

In Swagger, run `POST /api/eval/token` with the following body. Each request creates a fresh evaluation user. Copy the returned token into **Authorize** and keep it private.

```json
{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}
```

1. Run `GET /api/restaurants` with `min_spice=4`, `under=300` and `max_eta=30`. The v1 dataset returns four restaurants. The top result is D2114 at R085 for ₹272 with a 19-minute ETA.
2. Run `GET /api/restaurants/R085/menu` with the same filters to see all matching dishes at that restaurant.

Prices in requests and responses use whole rupees. The service compares integer paise internally. `under` excludes the limit and `max_price` includes it. Both respect the saved budget. Repeat `exclude` to add allergens to the profile restrictions for this request.

ETA combines preparation time and travel at a simulated 20 km/h. Evaluation users get an estimate based on the mean restaurant coordinates in their city. Registered users without coordinates can browse with a null ETA, but filtering by time requires coordinates.

## Run backend tests

From `backend`, use a test database migrated and seeded with the v1 dataset. The integration suite uses FastAPI's test client and needs no running server. Authentication tests roll back their writes. Catalogue tests use read-only transactions.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "integration_*.py" -v
```

## AI usage log

23 December 2026 · OpenAI Codex helped select the stack, wrote this starter and checked the HTTP routes with a temporary PostgreSQL 16 instance. The checks included missing and unreachable database configurations.

24–25 December 2026 · ChatGPT helped design and debug the SQLAlchemy models, migration, importer and authentication flow. Codex integrated the AI-assisted catalogue service, routes and tests, ran the backend suites on temporary PostgreSQL 16 and checked authenticated results against the v1 dataset across all six cities and four diets.
