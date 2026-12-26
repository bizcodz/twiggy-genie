# Twiggy Genie

Ask Genie for food that fits your diet, budget and delivery window. You can also use the same eight ordering tools in an external MCP client. All orders are simulated. No restaurant is contacted and no money changes hands.

## Phase 8 · Web ordering and live tracking

The browser UI lives in [frontend](frontend). The commerce API, Genie agent, MCP server and simulator live in [backend](backend). One FastAPI service serves both folders on the same origin. Only the frontend is public as static content. The catalogue comes from PostgreSQL. The Render Blueprint is included. Public deployment and the scored evaluation on the official intents are still pending.

### Walk through an order

1. Open [Twiggy Genie](http://127.0.0.1:8001/) after local setup. Each new demo session starts with a fresh Bengaluru evaluation user, a vegetarian diet, a peanut exclusion and a ₹500 budget. No shared test password is required.
2. Ask “Order something spicy under ₹300 in 30 minutes, no peanuts. I’m vegetarian.” Expand **Genie completed 5 steps** to see the result, MCP tool name and duration of each step. The browser only displays progress. Genie executes the tools on the server. Review the dish, quantity, city, estimate and total before deciding.
3. Choose **No, keep cart** to stop checkout. Try editing a quantity or switching to **Explore**. A valid change invalidates the previous quote. Choose **Review order** to get a fresh one.
4. Choose **Yes, place order** to simulate checkout. Track it in the conversation or open **Orders**. You can cancel while it is placed or accepted. For the second approval demo, start with an empty cart, set the budget to ₹3,000 and ask “Order seven D0452”.
5. Choose **Sign in** or **Create account** to keep your profile, cart and orders across logins. Demo orders and carts stay with the separate demo user. Select your city to open preferences. Use a test address and city-centre coordinates for the simulation. Changing preferences requires an empty cart. An account change starts a separate chat and cart context.

Use the speaker beside the latest reply for optional read-aloud where available. The microphone appears in browsers with speech recognition. If you enable it, your browser may use a speech service. Check the transcript before sending it. The site never submits dictated text automatically. The example food pictures are generated illustrations. Always refer to the catalogue fields for diet and allergen information.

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

## Deploy the whole service

The root [render.yaml](render.yaml) defines a Python web service launched from the repository root with `--app-dir backend`. Keep the sibling `frontend/` directory in the deployment. All browser assets are checked in. There is no Node build step. Import the Blueprint from the reviewed main branch and set `DATABASE_URL` privately in the host. Use the already migrated and seeded PostgreSQL instance or run the setup steps once against a fresh database. Startup performs no migrations or seed writes.

The app adds the exact host supplied by `RENDER_EXTERNAL_HOSTNAME` and its HTTPS origin to the MCP allowlist. Keep the FastAPI lifespan enabled. Automatic deploys are off so a subsequent release can be checked before promotion. The selected [free instance](https://render.com/docs/free) can sleep after inactivity. Factor in cold starts when testing remote clients.

Before sharing the deployed URL, use a private browser window to check the root page, `/health`, `/health/db`, a fresh evaluation session, a streamed preview, explicit approval, tracking and cancellation. Run MCP Inspector against the public HTTPS URL ending in `/mcp`. Never put a bearer in a query string. Verify service availability and account quotas through the judging window.

## Try a search

In Swagger, run `POST /api/eval/token` with the following body. Each request creates a fresh evaluation user. Copy the returned token into **Authorize** and keep it private.

```json
{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}
```

1. Run `GET /api/restaurants` with `min_spice=4`, `under=300` and `max_eta=30`. The v1 dataset returns four restaurants. The top result is D2114 at R085 for ₹272 with a 19-minute ETA.
2. Run `GET /api/restaurants/R085/menu` with the same filters to see all matching dishes at that restaurant.

Prices in requests and responses use whole rupees. The service compares integer paise internally. `under` excludes the limit and `max_price` includes it. Both respect the saved budget. Repeat `exclude` to add allergens to the profile restrictions for this request.

ETA combines preparation time and travel at a simulated 20 km/h. Evaluation users get an estimate based on the mean restaurant coordinates in their city. Registered users without coordinates can browse with a null ETA, but filtering by time requires coordinates.

## Chat with Genie

Use the same bearer token with `POST /api/genie/chat`. Start in Swagger with the Bengaluru profile above and this JSON body.

```json
{"message":"Order something spicy under ₹300 in 30 minutes, no peanuts"}
```

Genie should preview one Mysore Masala Dosa for ₹272 and wait. Keep the returned `conversation_id` and increment `turn_id` by one on each follow-up. A first turn starts at 1. Return the server's actual ID in place of the placeholder below.

```json
{"conversation_id":"<from first reply>","turn_id":2,"message":"yes"}
```

A standalone yes in response to a current preview can place a simulated order. A refusal stops checkout and leaves the cart intact. A fresh conversation cannot approve another conversation's preview. A stale or concurrent turn gets HTTP 409. Reuse the same turn number for a retry of the same message. Never generate another yes automatically. A failed network request can still have committed a cart edit or an order.

| New conversation | Follow-up turns | Expected behaviour |
| --- | --- | --- |
| “Something nice under ₹350” | “Show me spicy options” then “the second one” | One question, filtered choices and a fresh preview. |
| “Order Kadai Paneer from R025” | “Make it two” then “Swap the paneer for something less spicy” | Use a ₹1,200 Bengaluru profile. Quantity stays at two and the new dish has a lower spice level. |
| “Order seven D0452” | “Yes” then a separate “yes” | Use a ₹3,000 Bengaluru profile without a soy allergy. ₹2,002 requires two separate approvals. |
| “Order a dosa” | “Yes”, “Track my order”, “Cancel my order” | Show events and cancel before preparation starts. |

The default response is JSON. For streaming, send `Accept: text/event-stream` with the same POST body and bearer. The stream sends `start`, `tool_start`, `tool_end`, `delta` and `done` events. Each delta contains a text fragment. The final event carries the full reply, trace and any cart, options, preview or order for this turn. An interrupted stream can end with `error`. An absent cart snapshot means refresh via `GET /api/cart` when needed, including after placement. Quote and challenge IDs stay server-side.

The default planner runs locally using a TF-IDF preference classifier, catalogue vocabulary and exact rules for transactions. It supports English and a few Hindi words. Ask for one dish at a time. Ambiguous phrasing may lead to a clarification. Prices and availability come from MCP and checkout wording uses templates.

### Optional AI suggestions

1. Create a private key at [Groq Console](https://console.groq.com/keys). Set `GROQ_API_KEY` only on the server, either in the ignored `backend/.env` or the hosting service’s environment settings. Restart FastAPI. Provider quotas and costs apply.
2. Check `GET /api/genie/capabilities` for `ai_available`. This flag indicates key configuration only. To test the provider, turn on **AI suggestions** under the message box and ask “I’d love a crisp savoury crepe under ₹300 in 30 minutes, no peanuts”. The equivalent chat request includes `"use_ai": true`.
3. **AI suggestions · Groq** indicates Genie used a validated prediction from `openai/gpt-oss-120b`. It can interpret a craving, add filters or choose one clarifying question. Pick a listed dish to see a preview. **Using local search** indicates fallback. Check for this label before reporting live AI results.

The switch starts off and resets on account changes. Eligible requests send the current message to Groq. Keep personal details out of chat. Some obvious identifiers are filtered. The server never appends saved profiles, history, tool responses or credentials to the model prompt. A lookup can only produce choices or a question. Edits, approval, cancellation and tracking use local logic. The model cannot place an order. A timeout, bad response or rate limit falls back to local search. The demo limits planner attempts to 8 per minute and 90 per rolling day per process. Use a shared rate limiter before scaling.

## Connect an MCP client

Start FastAPI with its default lifespan enabled. Use **Streamable HTTP** and the exact endpoint `http://127.0.0.1:8001/mcp` for local development. For a hosted instance, use its HTTPS origin followed by `/mcp`. The public deployment is pending.

1. Obtain a fresh token with `POST /api/eval/token` and the JSON profile above, or use the token returned by normal login. Sessions last up to 24 hours and logout revokes them.
2. In MCP Inspector, choose HTTP and supply the URL and a private `Authorization` header with value `Bearer <token>`. Use the same header for every request. Keep the token out of URLs, chat prompts, tool arguments and version control.
3. Connect and list tools. The server returns eight typed contracts. The table below shows an example session using the profile above. Replace placeholders with actual IDs from the preceding calls in the same session. Only place or cancel on an explicit request.

| Tool | Example arguments | What to check |
| --- | --- | --- |
| `search_restaurants` | `{"min_spice":4,"under":300,"max_eta":30}` | Four matching restaurants. The first is R085. |
| `get_menu` | `{"restaurant_id":"R085","min_spice":4,"under":300,"max_eta":30}` | D2114 costs ₹272 and takes 19 minutes. |
| `add_to_cart` | `{"dish_id":"D2114","expected_version":0,"limits":{"under":300,"max_eta":30}}` | One serving, version 1. |
| `view_cart` | `{}` | The same total as the commerce API. |
| `preview_order` | `{}` | Display the itemized preview and wait for approval. |
| `place_order` | `{"confirmation_id":"<from preview>"}` | Either a receipt or another approval challenge for totals above ₹2,000. |
| `track_order` | `{"order_id":"<from receipt>"}` | The order status and event history. |
| `cancel_order` | `{"order_id":"<from receipt>"}` | Allowed until preparation starts, 45 seconds into the demo. |

Success returns a JSON object as `structuredContent` and the equivalent JSON in text. On a tool error, inspect `isError` and the text JSON's `code` and `message`. A missing, expired or revoked bearer gets HTTP 401. Never retry a cart addition blindly.

The server uses stateless JSON responses. The SDK sends `Accept: application/json, text/event-stream` and `Content-Type: application/json` for POST. A plain browser GET is not a connectivity test. An authenticated GET returns 405 because there is no standalone event stream.

Local loopback hosts are enabled by default. For deployment, set `MCP_ALLOWED_HOSTS` to the public host name, including any nonstandard port. Set `MCP_ALLOWED_ORIGINS` to trusted full origins such as `https://orders.example.org` if the client sends Origin. Both accept comma-separated entries. Preserve Host and Authorization at the HTTPS proxy. Do not use wildcards.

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

An edit that changes items or limits invalidates pending previews. A rejected edit or an unchanged request preserves them.

## Preview and place a simulated order

The four routes below use the existing schema. They simulate a delivery without charging money or contacting a restaurant.

1. Call `POST /api/orders/preview` with the same bearer token. The response includes the itemized cart, city, total, ETA, `confirmation_id`, `expires_at` and `requires_second_approval`. Registered users need an address and coordinates. Evaluation users use the city estimate.
2. Display the quote and wait for an explicit approval. Only then call `POST /api/orders/place` with `{"confirmation_id":"<id from preview>"}`. Use the original session. A preview lasts five minutes.
3. For a total strictly above ₹2,000 the response is `AWAITING_SECOND` with no order. Show the total again. After a separate approval call the same route with `{"confirmation_id":"<original id>","second_challenge_id":"<challenge from first approval>"}`. The original expiry still applies.
4. A successful placement returns `PLACED`, an `order_id`, receipt lines and the first event. Track it with `GET /api/orders/{order_id}`. Cancel with `POST /api/orders/{order_id}/cancel` while the order is PLACED or ACCEPTED.

Use a fresh Bengaluru evaluation profile with a ₹3,000 budget and no soy allergy to test seven D0452 portions at ₹2,002. With a Pune profile and the same budget, twenty D0559 portions cost exactly ₹2,000 and require one approval. Never log tokens, confirmation IDs or second challenges in screenshots or chat traces.

If a cart, profile, price or destination changes, review the current cart and request a fresh preview. A consumed confirmation cannot place a second order. Only the client can establish that the user actually said yes.

The simulator starts with the API and wakes up after placement. Demo transitions occur 15, 45, 75 and 105 seconds after placement. The ETA in minutes still describes the food and travel estimate. Tracking and cancellation also check elapsed time, so a delayed worker cannot extend the cancellation window.

## Run backend tests

From `backend`, use a dedicated test database migrated and seeded with the v1 dataset. The integration suite uses FastAPI's test client and needs no running server. Authentication, cart, order, MCP and Genie integration tests roll back their writes. The MCP suite uses the official Python client against the ASGI app. Catalogue tests use read-only transactions.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "integration_*.py" -v
```

### MCP verification

The Phase 6 review used MCP Inspector CLI 2.21.0 against Uvicorn over HTTP with disposable PostgreSQL 16. All eight tools ran across 28 calls, including intentional rejections. A separate concurrency check raced eight pairs of placement requests and observed eight orders. These are protocol and commerce tests. The official natural-language intent evaluation is still pending.

## AI usage log

23 December 2026 · OpenAI Codex helped select the stack, wrote this starter and checked the HTTP routes with a temporary PostgreSQL 16 instance. The checks included missing and unreachable database configurations.

24–25 December 2026 · ChatGPT helped design and debug the SQLAlchemy models, migration, importer and authentication flow. Codex integrated the AI-assisted catalogue service, routes and tests, ran the backend suites on temporary PostgreSQL 16 and checked authenticated results against the v1 dataset across all six cities and four diets.

26 December 2026 · Codex implemented and tested cart validation, persistence, transaction handling and preview invalidation. The review included concurrent HTTP requests against disposable PostgreSQL 16 and a read-only check of the Neon schema and catalogue counts.

26 December 2026 · Codex implemented checkout, order tracking, cancellation and the status simulator. Tests covered expired approvals, cross-user and cross-session attempts, competing requests, receipt snapshots, rollback and the ₹2,000 boundary.

26 December 2026 · Codex implemented the eight MCP tools with the official Python SDK, added transport and database tests and checked both MCP Inspector and the Python client. The review included cross-account isolation, catalogue injection fixtures and simultaneous checkout requests.

26 December 2026 · Codex built the local Genie agent, MCP client, conversation reservations and streaming chat API. Testing caught “something nice” incorrectly matching a dessert phrase. Matching phrases of the same length and adding a regression test restored the clarification. The official scored intent evaluation remains a separate deliverable.


26 December 2026 · Codex implemented the same-origin web client, profile editing, personalized picks, streamed order updates, tests and deployment configuration. OpenAI image generation provided the mascot, basket and dish illustrations. The browser walkthrough used Chromium and an isolated seeded PostgreSQL database. Self-hosted Plus Jakarta Sans and Lucide icons are covered by [their licenses](frontend/assets/NOTICE.txt).

26 December 2026 · Codex separated the frontend, improved sign-in and the MCP trace, and added opt-in Groq preference planning. The review used 44 unit tests, 60 integration tests and Chromium. Mocked provider responses exercised success and fallback. A live Groq request and official scored evaluations are still pending.
