# Twiggy Genie

A food ordering project for the Twiggy Genie challenge. The goal is to let a web assistant and external MCP clients use the same commerce tools.

## Phase 4 · Cart API

FastAPI serves health checks, signup, login, logout, profiles, evaluation tokens, restaurant search, menus and authenticated carts. Checkout, the order simulator, the MCP server, Genie and the intent evaluation suite are pending.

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

## Try a cart edit

With the same bearer token, call `GET /api/cart`. A new account starts with an empty view at version 0. Send the following body to `POST /api/cart/items` to add the dosa from the search example.

```json
{
  "dish_id": "D2114",
  "expected_version": 0,
  "limits": {"diet": "veg", "exclude": ["peanut"], "under": 300, "max_eta": 30}
}
```

The response shows ₹272, a 19-minute ETA and version 1. Search filters apply to one query. Pass the customer's restrictions as `limits` on the edit to retain them for the cart. The service reloads the profile and menu prices and checks the entire proposed cart before saving.

Try `{"action":"set","dish_id":"D2114","quantity":2,"expected_version":1}`. The server returns HTTP 409 with `OVER_BUDGET` because ₹544 exceeds the saved ₹500 budget. The cart stays at version 1 with one portion.

| Action | Meaning |
| --- | --- |
| `add` (default) | Increase a dish's quantity by the supplied amount, defaulting to one. |
| `set` | Set an existing dish to a positive quantity. |
| `replace` | Swap `dish_id` for `replacement_id` at the same restaurant. Keep the previous quantity unless one is supplied. |
| `remove` | Delete the selected line. |
| `clear` | Empty the cart and reset temporary limits. Saved dietary restrictions remain in force. |

Send the displayed `expected_version` with every edit. On `STALE_CART`, reload the cart before deciding what to change. Omitting the version allows cumulative additions, including repeated requests. Never retry an unversioned add blindly. Ask before clearing the cart to switch restaurants.

An edit that changes items or limits invalidates pending previews. A rejected edit or an unchanged request preserves them. The flag `requires_second_approval` is true above ₹2,000. This phase does not place orders or collect approvals.

## Run backend tests

From `backend`, use a test database migrated and seeded with the v1 dataset. The integration suite uses FastAPI's test client and needs no running server. Authentication and cart tests roll back their writes. Catalogue tests use read-only transactions.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "integration_*.py" -v
```

## AI usage log

23 December 2026 · OpenAI Codex helped select the stack, wrote this starter and checked the HTTP routes with a temporary PostgreSQL 16 instance. The checks included missing and unreachable database configurations.

24–25 December 2026 · ChatGPT helped design and debug the SQLAlchemy models, migration, importer and authentication flow. Codex integrated the AI-assisted catalogue service, routes and tests, ran the backend suites on temporary PostgreSQL 16 and checked authenticated results against the v1 dataset across all six cities and four diets.

26 December 2026 · Codex implemented and tested cart validation, persistence, transaction handling and preview invalidation. The review included concurrent HTTP requests against disposable PostgreSQL 16 and a read-only check of the Neon schema and catalogue counts.
