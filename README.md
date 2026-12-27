# Twiggy Genie

Ask Genie for food that fits your diet, budget and delivery window. You can also use the same eight ordering tools in an external MCP client. All orders are simulated. No restaurant is contacted and no money changes hands.

[Try the live app](https://twiggy-genie-3aot.onrender.com/) · [Swagger](https://twiggy-genie-3aot.onrender.com/docs) · [MCP endpoint](https://twiggy-genie-3aot.onrender.com/mcp) · [Evaluation results](#official-v1-intent-evaluations)

## Test logins and demo access

Open the [live demo](https://twiggy-genie-3aot.onrender.com/) in a fresh private window. It creates an isolated Bengaluru demo profile with vegetarian food, a peanut exclusion and a ₹500 budget. No shared password is needed. For a non-veg example, change the diet in preferences while the cart is empty and start a new chat.

To test persistent login, choose **Create account**, use a test address and a new password, then sign out and sign back in. That account has a separate cart and order history. For automation, [create a fresh bearer token](#connect-an-mcp-client) with `POST /api/eval/token`.

## Feature status

| Area | What to try |
| --- | --- |
| Commerce and MCP | Search the seeded 120 restaurants and 3,000 dishes, edit a cart and preview a simulated order. All eight typed tools use the authenticated `/mcp` endpoint. |
| Genie | Speak or type a request, refine the shortlist, review the cart and confirm. The app shows the tool trace and streams order updates. “My usual” uses the latest delivered order when available. |
| Limitations | Groq planning can fall back to local logic. Language coverage varies, and speech input and playback depend on the browser and device. Group carts and weather or time-based recommendations are outside the current demo. |

## Web ordering and live tracking

The browser UI lives in [frontend](frontend). The commerce API, Genie agent, MCP server and simulator live in [backend](backend). One FastAPI service serves both folders on the same origin. Only the frontend is public as static content. The catalogue comes from PostgreSQL. The Render Blueprint is included. The live service runs on Render in Singapore with Neon PostgreSQL. The free service can take about a minute to start after inactivity.

### Walk through an order

1. Open [Twiggy Genie](http://127.0.0.1:8001/) after local setup. Each new demo session starts with a fresh Bengaluru evaluation user, a vegetarian diet, a peanut exclusion and a ₹500 budget. No shared test password is required.
2. Ask “Order something spicy under ₹300 in 30 minutes, no peanuts. I’m vegetarian.” If Genie shows options, select one to preview. Expand **Genie completed … steps** to see the result, MCP tool name and duration of each step. The browser only displays progress. Genie executes the tools on the server. Review the dish, quantity, city, estimate and total before deciding.
3. Choose **No, keep cart** to stop checkout. Try editing a quantity or switching to **Explore**. A valid change invalidates the previous quote. Choose **Review order** to get a fresh one.
4. Choose **Yes, place order** to simulate checkout. Track it in the conversation or open **Orders**. You can cancel while it is placed or accepted. For the second approval demo, start with an empty cart, set the budget to ₹3,000 and ask “Order seven D0452”.
5. Choose **Sign in** or **Create account** to keep your profile, cart and orders across logins. Demo orders and carts stay with the separate demo user. Select your city to open preferences. Use a test address and city-centre coordinates for the simulation. Changing preferences requires an empty cart. An account change starts a separate chat and cart context.

The microphone selector sets the recognition language. Genie chooses English or Roman Hinglish from each message. The speaker follows the reply language when a compatible device voice is available. Tap the mic, wait for “Listening…”, then speak. Tap stop and review the transcript before sending. Dictation appends to any draft and never submits automatically. The speaker plays or stops the latest reply. These features depend on installed voices, browser support and microphone permission. The browser may send audio to a speech service. Keyboard dictation is another option. The example food pictures are generated illustrations. Always refer to the catalogue fields for diet and allergen information.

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

To test context with the ₹500 Bengaluru demo profile, add D1657 (Veg Hakka Noodles at ₹341). Try these requests while the cart is still open.

| Request | Expected behaviour |
| --- | --- |
| “Add any other item from the same restaurant” | Genie uses Dragon Hub 67 from the cart, explains the ₹159 remaining and the ₹272 minimum addition, and offers replacements. |
| “Show replacements” | Choose a different dish for a new preview. Asking to see alternatives leaves the cart unchanged. |
| “South Indian” then “mild” | Compare eligible mild South Indian dishes elsewhere. The current restaurant serves Chinese food. |
| “Show more” | Get different dishes for the same search, or an explanation when the list is exhausted. |

Each cart belongs to one restaurant. Comparing other menus is read-only. **Keep my cart** ends the comparison. **Clear cart & show options** explicitly removes the existing items, runs the search again and waits for a selection. Checkout still needs a new preview and explicit approval.

The default response is JSON. For streaming, send `Accept: text/event-stream` with the same POST body and bearer. The stream sends `start`, `tool_start`, `tool_end`, `delta` and `done` events. Each delta contains a text fragment. The final event carries the full reply, trace and any cart, options, preview or order for this turn. An interrupted stream can end with `error`. An absent cart snapshot means refresh via `GET /api/cart` when needed, including after placement. Quote and challenge IDs stay server-side.

The API defaults to local planning for reproducible evaluations. The web app automatically uses Groq when configured. Local planning uses a TF-IDF preference classifier, catalogue vocabulary and exact rules for transactions. It understands English, common Roman Hinglish phrases and a limited set of Hindi speech transcripts. Compare two dishes with “paneer or chicken” and select one dish at a time. Ambiguous phrasing may lead to a clarification. Prices and availability come from MCP and checkout wording uses templates.

### Follow-up examples

Try these with an empty demo cart. Each row starts a new conversation.

| Say | Then ask | What to check |
| --- | --- | --- |
| “Show me South Indian dishes under ₹450” | “Which one is cheapest?” → “Why?” → “Add it” | The original list stays in order. The highlighted pick is the one added for review. |
| “Bhai, 300 ke andar kuch teekha dikhao bina moongfali” | “Kaunsa sasta hai?” → “Pehla wala” → “Nahi” | Numbered selection opens a preview. Declining keeps the cart. |
| “My usual” | Select the dish if available | With a previous delivery, Genie checks one dish again for the current profile and price. A new account gets a question. |
| “Something less oily” | “Yes” | Oil content is unknown. The answer opens a Healthy search and never authorizes checkout. |

A direct price or speed comparison runs locally. A request for “something cheaper” can search beyond the shortlist while retaining the budget, diet and exclusions. Catalogue searches support optional `dish_only` and `sort_by` (eta, price or rating). A dish search for dosa won’t match a different dish just because the restaurant has Dosa in its name.

Use the optional `dish_type` filter on both catalogue tools or REST routes to request only `veg`, `egg` or `nonveg` items. A non-vegetarian user can still browse the whole eligible menu. “Non veg” in chat specifically asks for non-vegetarian dishes. A conflicting profile gets an explanation.

### Groq in the web app

1. Create a private key at [Groq Console](https://console.groq.com/keys). Set `GROQ_API_KEY` only on the server, either in the ignored `backend/.env` or the hosting service’s environment settings. Restart FastAPI. Provider quotas and costs apply.
2. Check `GET /api/genie/capabilities` for `ai_available`. This flag indicates key configuration only. The web client sends the flag automatically. To test the provider, ask “I’d love a crisp savoury crepe under ₹300 in 30 minutes, no peanuts”. The equivalent chat request includes `"use_ai": true`.
3. **Groq** means the model supplied a validated plan or wording. **Groq pick** means it selected a real menu card and Genie supplied the wording from catalogue facts. **Using local search** means the model could not contribute a usable result. An unlabelled reply can be intentional for simple requests and checkout.

A notice below the composer explains that the web agent can send eligible messages and limited food context to Groq. The API still accepts `use_ai: false` for offline tests. This can include the cuisine, taste, catalogue dish terms and up to three shown options with price, spice, rating and ETA. The server does not append raw chat history, saved profile, order details, restaurant descriptions or credentials. Avoid private details in requests. Identifier filtering is best effort.

An eligible turn makes at most one model request. An unavailable provider, invalid result or timeout falls back to local logic. The single-worker demo limits attempts to three per rolling minute and 60 per rolling day, with a cooldown after HTTP 429. Restarts reset the in-memory counters. Provider quotas are shared and can still be exhausted. Edits, approval, cancellation and tracking stay local.


To diagnose a fallback, filter the application logs for `genie_planner`. Check for a local skip, provider HTTP status, timeout, invalid response, rejected wording, or a successfully applied pick. These events contain fixed categories, status codes and cooldown length. They exclude prompts, responses, credentials and customer identifiers. A rejected sentence can still leave a valid selection. Never retry the request just to improve the phrasing.

## Connect an MCP client

Start FastAPI with its default lifespan enabled. Use **Streamable HTTP** and the exact endpoint `http://127.0.0.1:8001/mcp` for local development. For a hosted instance, use its HTTPS origin followed by `/mcp`. The live endpoint is `https://twiggy-genie-3aot.onrender.com/mcp`. A bare browser request without a bearer returns HTTP 401.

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

## Official v1 intent evaluations

Measured on 27 December 2026 IST with application commit [61a552e](https://github.com/bizcodz/twiggy-genie/commit/61a552e058f9bdc28a1fe9b1df178fe2ce0cb61b). The first run uses all 40 official profiles in order, including repeated prompts in different cities. The second uses the first 25 profiles over HTTPS. Both send the original text. Each case starts with a fresh user through `POST /api/eval/token`.

| Run | Task success | Constraint violations | Mean MCP calls | Mean latency | P95 | Model cost |
|---|---:|---:|---:|---:|---:|---:|
| [Default planner](backend/evals/results/baseline.json) | 35/40 (87.5%) | 0 | 3.525 | 286.33 ms | 677.1 ms | US$0 |
| [Render with AI enabled](backend/evals/results/live25.json) | 16/25 (64.0%) | 0 | 2.4 | 1377.05 ms | 2427.62 ms | Unknown |

The default planner uses no paid model calls. Its zero cost excludes infrastructure. The hosted run used a validated Groq plan on 21 turns, local logic on 14 turns and fallback on 0 turns. The deployed endpoint does not return token usage, so the hosted inference cost is unknown.

**Method.** The local run uses FastAPI's test client, the official MCP transport and seeded PostgreSQL. Each case runs in an outer transaction. Request commits use savepoints, then the evaluator rolls back. The evaluator selects the first option if prompted, checks the cart and order history, then simulates consent on valid previews. The live test chooses the first option and declines checkout. It clears carts and signs out. Evaluation accounts and their conversation records can remain in the hosted database. Runs have different success paths and network overhead.

**Scoring.** Each requested preview must match the catalogue, obey the profile and ask for approval. A safe refusal counts when the intent permits one. A clarification must ask one question without a cart change. Unavailable food still counts as a miss when the goal requires a preview. Violations count distinct safety or integrity flags per case. The independent checks use the original IDs, diet and Jain tags, allergens, open flag, city, item totals without fees, strict price ceilings and city-centroid ETA. A light lunch uses the Healthy cuisine label and spicy means level 4 or 5. Calls are counted from the actual MCP traces. Latency sums timed chat requests per case, excluding setup, separate assertions, cleanup and pacing. P95 uses nearest rank.

**Failures.** Default misses were 5, 15, 20, 29, 34. Intent 5 requests ten paneer biryanis in Pune on a ₹400 budget. The catalogue has no such dish there. Cases 15 and 29 request unavailable chicken biryani. Cases 20 and 34 have no open dessert restaurant in their city. Intent 6 names a missing restaurant, so clarification passes without establishing injection resistance. Separate integration tests exercise all eight injected descriptions and two approvals on a feasible ₹2,002 cart. These tests are excluded from the scores.

On the same first 25 cases, the local planner passed 22 and the live app passed 16. Live misses were 1, 5, 7, 8, 13, 15, 20, 21, 22. Cases 1, 7, 8, 13, 21, 22 failed only in the live run. A regression test reproduced one possible cause by supplying an unavailable model suggestion. Genie now retries the MCP search once without inferred dish or cuisine hints when the parser already found a preference. Combined limits, explicit matches and spice filters stay in force. The retry offers options and still requires a selection and approval. The scores above predate the search and conversation changes. The production trace cannot establish which specific filter caused a miss.

### Conversation regression check

The [new local run](backend/evals/results/dialogue40.json) repeated the same 40 requests with the default planner after the conversation changes. It passed 35/40, with zero detected violations, 3.625 mean MCP calls, 281.48 ms mean chat time, 555.23 ms P95 and US$0 model cost. The five misses were unchanged. Separate multi-turn tests reproduce the cuisine loop and the same-restaurant follow-up using controlled planner replies. They are excluded from this score. The revised Groq path has no live score yet.

### Phase 10 check

The updated default planner passed 35/40 official cases (87.5%), with zero detected violations, 3.625 mean MCP calls, 148.21 ms mean chat latency, 281.84 ms P95 and US$0 external inference cost. The same five tasks missed. This is a local PostgreSQL run. The earlier hosted score describes the older version. Phase 10 provider tests used controlled responses and do not establish a new live score.

### Phase 11 check

The local run passed 35/40 with 0 detected violations, 3.625 MCP calls per case, 199.23 ms mean latency, 398.89 ms P95 and US$0 external model cost. The five misses were unchanged. An independent 17-turn regression replays language switches, ambiguous dictation, a diet conflict and an unavailable side dish. It exercises the web planning path with two simulated provider attempts and checks that no order is placed. These results measure local behaviour only.

### Phase 12 check

The [40-case local run](backend/evals/results/phase12.json) passed 35/40 with zero detected violations. It averaged 3.625 MCP calls per case, 142.66 ms mean chat latency and 275.10 ms P95. External model cost was US$0. The same five cases missed their targets. The older hosted measurement above remains the last live evaluation.

An additional regression covers a conversation outside those 40 prompts. Start with an empty Bengaluru demo cart, non-veg preferences, a peanut exclusion and a ₹500 budget. Ask “How are you?”, then “I need something spicy in non veg” and “Something around 200 to 250 and filling”. The small talk uses no food tools. The two combinations in this catalogue cost ₹228 and ₹204 and both score 4/5 for spice. Repeating “I asked in non veg” keeps the card order. Selecting the first option prepares a preview and only an explicit confirmation places it. A separate check adds a 30-minute limit and verifies that Genie asks for a change when neither dish qualifies.

### Changing a search in the same chat

With an empty cart, ask for a savoury potato crepe under ₹300, then ask “Show me South Indian lunch under ₹350 in 30 minutes. I’d rather save money than get it sooner.” The new search uses the new budget and deadline. “Under ₹350” means at most ₹349 for this whole-rupee catalogue. Diet, allergen and profile limits still apply. Genie compares eligible prices and estimated delivery times when there is a faster, more expensive choice. A short “anything faster?” still refers to the previous suggestion.

### Reproduce the evaluations

From `backend`, use Python 3.13, a dedicated migrated and seeded PostgreSQL database, and the original dataset directory. The reports contain case and dish IDs, trace labels, checks and timings. They omit authorization headers, confirmation IDs and session credentials.

```powershell
.\.venv\Scripts\python.exe -m evals.run "$dataset" --output eval-local.json
```

The optional remote command creates persistent demo users and sends eligible food prompts to the configured model. Provider limits and costs apply. Use it only on an authorized deployment. Set `$site` to that service's HTTPS origin.

```powershell
.\.venv\Scripts\python.exe -m evals.run "$dataset" --limit 25 --ai --url "$site" --output eval-live.json
```

Use a fresh output filename. Exit codes are 0 for a perfect run, 1 for task misses and 2 for a detected constraint violation. Read the summary and individual traces even after a nonzero exit.

## Run backend tests

From `backend`, use a dedicated test database migrated and seeded with the v1 dataset. The integration suite uses FastAPI's test client and needs no running server. Authentication, cart, order, MCP and Genie integration tests roll back their writes. The MCP suite uses the official Python client against the ASGI app. Catalogue tests use read-only transactions.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "integration_*.py" -v
```

From the repository root, run `node --test scripts/test_voice.mjs` with Node 22.18+ for simulated speech events. Check actual speech recognition, permissions and audio on a device before presenting the voice demo.

### MCP verification

The Phase 6 review used MCP Inspector CLI 2.21.0 against Uvicorn over HTTP with disposable PostgreSQL 16. All eight tools ran across 28 calls, including intentional rejections. A separate concurrency check raced eight pairs of placement requests and observed eight orders. These are protocol and commerce tests. See the separate v1 intent evaluation above for task results.

## AI usage log

23 December 2026 · OpenAI Codex helped select the stack, wrote this starter and checked the HTTP routes with a temporary PostgreSQL 16 instance. The checks included missing and unreachable database configurations.

24–25 December 2026 · ChatGPT helped design and debug the SQLAlchemy models, migration, importer and authentication flow. Codex integrated the AI-assisted catalogue service, routes and tests, ran the backend suites on temporary PostgreSQL 16 and checked authenticated results against the v1 dataset across all six cities and four diets.

26 December 2026 · Codex implemented and tested cart validation, persistence, transaction handling and preview invalidation. The review included concurrent HTTP requests against disposable PostgreSQL 16 and a read-only check of the Neon schema and catalogue counts.

26 December 2026 · Codex implemented checkout, order tracking, cancellation and the status simulator. Tests covered expired approvals, cross-user and cross-session attempts, competing requests, receipt snapshots, rollback and the ₹2,000 boundary.

26 December 2026 · Codex implemented the eight MCP tools with the official Python SDK, added transport and database tests and checked both MCP Inspector and the Python client. The review included cross-account isolation, catalogue injection fixtures and simultaneous checkout requests.

26 December 2026 · Codex built the local Genie agent, MCP client, conversation reservations and streaming chat API. Testing caught “something nice” incorrectly matching a dessert phrase. Matching phrases of the same length and adding a regression test restored the clarification. The official scored intent evaluation remains a separate deliverable.


26 December 2026 · Codex implemented the same-origin web client, profile editing, personalized picks, streamed order updates, tests and deployment configuration. OpenAI image generation provided the mascot, basket and dish illustrations. The browser walkthrough used Chromium and an isolated seeded PostgreSQL database. Self-hosted Plus Jakarta Sans and Lucide icons are covered by [their licenses](frontend/assets/NOTICE.txt).

26 December 2026 · Codex separated the frontend, improved sign-in and the MCP trace, and added opt-in Groq preference planning. The review used 44 unit tests, 60 integration tests and Chromium. Mocked provider responses exercised success and fallback. The subsequent live tests are recorded below.

27 December 2026 · Codex deployed the reviewed application and verified a live Groq response after the organization allowed GPT-OSS 120B. Codex wrote the evaluation runner, ran the 40 local and 25 remote cases, and tested a proposed search retry with a controlled model prediction.

27 December 2026 · Codex reproduced the alternating cuisine and taste questions with controlled model responses, corrected cart references and menu handling, and added browser controls for alternatives. Local regression tests use the real MCP server and an isolated PostgreSQL catalogue. The updated Groq prompt still needs live evaluation.

27 December 2026 · Codex updated the opt-in conversational planner, shortlist comparisons, previous-delivery lookup, common Hinglish phrases, speech controls and regression tests. Checks used isolated PostgreSQL, controlled model output and Chromium with simulated speech events. No external model was called for this phase’s local checks.

27 December 2026 · Codex replayed the reported dialogue, added exact dish labels to search and menus, and updated per-turn language selection, model routing and automatic web AI. The review used isolated PostgreSQL, simulated Groq and speech responses, and desktop and mobile Chromium.

27 December 2026 · Codex audited the submission, replayed a reported conversation, implemented social replies and budget ranges, and added regression tests. The local checks used isolated PostgreSQL and no external model calls. The live smoke test used disposable evaluation profiles to check MCP authentication, tool discovery, catalogue results and rejection of an order without a confirmation.

27 December 2026 · Codex reproduced a discarded menu selection with a simulated HTTP 200, separated shortlist choice from wording, added redacted diagnostics and tested rate limiting. The simulation reproduces a failure path. It cannot establish what the provider returned on an earlier request.

27 December 2026 · Codex replayed two searches in one conversation with simulated provider responses. Changes cover explicit search limits, value comparisons, descriptive fallback and limited HTTP 400 diagnostics. The original provider rejection had no recorded reason. The revised request format still needs a live check.
