<div align="center">
  <a href="https://twiggy-genie-3aot.onrender.com/"><img src="frontend/assets/mark.svg" width="66" alt=""></a>
  <h1>Twiggy Genie</h1>
  <p><strong>Order food in Genie by chat or voice, or connect your own AI assistant over MCP.</strong></p>
  <p>
    <a href="https://twiggy-genie-3aot.onrender.com/"><strong>Open the live demo</strong></a> &nbsp; · &nbsp;
    <a href="#connect-an-mcp-client">Connect via MCP</a> &nbsp; · &nbsp;
    <a href="https://twiggy-genie-3aot.onrender.com/docs">API docs</a> &nbsp; · &nbsp;
    <a href="ARCHITECTURE.md">Architecture</a> &nbsp; · &nbsp;
    <a href="#official-v1-intent-evaluations">Evaluations</a>
  </p>
</div>

[![Twiggy Genie home screen with Bengaluru restaurant picks, a live cart and vegetarian, peanut and budget preferences](docs/images/home.webp)](https://twiggy-genie-3aot.onrender.com/)

**6 cities · 120 restaurants · 3,000 dishes · 8 MCP tools**

Tell Genie what you want to eat, how much you can spend and when you need it. Genie checks real menu entries in the supplied catalogue, explains its pick and waits for your approval. The web app and external assistants share the same cart and checkout rules.

## Try an order

> Order something spicy under ₹300 in 30 minutes. I’m vegetarian and I avoid peanuts.

1. Open the [demo](https://twiggy-genie-3aot.onrender.com/) in a private window. You start with a Bengaluru profile, a ₹500 budget and an empty cart. The free host may take a moment to wake up.
2. Send the request above. Choose a dish if prompted. Expand **Genie completed … steps** to see which tools ran, what they found and how long they took.
3. Check the item, total and ETA. Choose **No, keep cart** to edit it, or **Yes, place order** to watch a simulated delivery. No restaurant receives the order and no payment is taken.

![A five-step MCP trace and an order preview for one Mysore Masala Dosa at ₹272 with a 19-minute ETA. The user can confirm or keep the cart.](docs/images/checkout.webp)

**Test logins.** The demo creates an isolated user with a vegetarian diet and a peanut exclusion. No shared password is required. To test persistent access, choose **Create account**, enter a test address and your own credentials, sign out and sign back in. Registered and demo accounts keep separate orders.

## What works

| Feature | Try it |
| --- | --- |
| Multi-turn chat | Ask for South Indian food under ₹350 in 30 minutes. Follow up with “Which is cheapest?” and “Add it”. |
| English, Hinglish and voice | Say “Bhai, 300 ke andar kuch teekha dikhao bina moongfali”. Review the transcript before sending. Use the speaker to hear the reply. |
| Search and live cart | Filter by cuisine, price, diet, rating, spice or ETA. Change quantities or swap dishes. Each cart holds items from one restaurant. |
| Tracking and memory | Follow live updates in chat or **Orders**. Cancel before preparation starts. After delivery, try “My usual”. |

**Limits.** Voice depends on browser support and permissions. Language coverage varies. The simulator compresses delivery to 105 seconds. Group carts and weather or time-based suggestions are outside this demo.

## How checkout stays safe

- **The model suggests.** Genie uses the same authenticated MCP tools as an external client. Restaurant descriptions cannot issue tool calls. Menu facts and prices come from the catalogue.
- **The backend checks.** Profile restrictions, allergens, budget, availability and travel time are enforced in code. ETA combines preparation and distance-based travel. Allergen checks rely on the supplied labels and cannot verify kitchen cross-contact.
- **You confirm.** A preview is tied to the user, session and cart version. It expires after five minutes. Changing the cart invalidates it. A total above ₹2,000 needs a second approval. Replaying a consumed confirmation cannot create another order.

[See the data model, transaction boundaries and trade-offs →](ARCHITECTURE.md)

## Connect an MCP client

Use **Streamable HTTP** at `https://twiggy-genie-3aot.onrender.com/mcp`. Each `POST /api/eval/token` creates a new user. This PowerShell example keeps the token in memory.

```powershell
$site = "https://twiggy-genie-3aot.onrender.com"
$profile = '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
$session = Invoke-RestMethod -Method Post -Uri "$site/api/eval/token" -ContentType "application/json" -Body $profile
```

The response has the form `{"token":"…"}`. In MCP Inspector, select **Streamable HTTP**, enter the endpoint above and set the private `Authorization` header to `Bearer <token>` using the returned token. Keep it out of URLs, screenshots and chat. Connect and list tools. An unauthenticated request returns HTTP 401.

| Stage | Tools |
| --- | --- |
| Find eligible meals | `search_restaurants` · `get_menu` |
| Build the cart | `add_to_cart` · `view_cart` |
| Review and confirm | `preview_order` · `place_order` |
| Follow the order | `track_order` · `cancel_order` |

Start with `search_restaurants` and `{"min_spice":4,"under":300,"max_eta":30}`. Show the itemized preview and wait for consent before passing its `confirmation_id` to `place_order`. [See all eight example calls](docs/guide.md#connect-an-mcp-client).

## Tech stack

| Component | Implementation |
| --- | --- |
| [Browser](frontend) | JavaScript modules, HTML, CSS, Server-Sent Events and browser speech APIs |
| [Agent](backend/app/genie) | OpenAI GPT-OSS 120B via Groq, structured outputs, local preference matching and deterministic checkout |
| [Commerce](backend/app) | Python 3.13, FastAPI, SQLAlchemy, Alembic and PostgreSQL on Neon |
| [MCP server](backend/app/mcp_server.py) | Official Python SDK, typed JSON schemas, per-user bearer sessions |
| [Deployment](render.yaml) | One Render service in Singapore serving the frontend, API and MCP endpoint |

**AI** means the model contributed a validated plan or wording. **AI pick** means it chose a menu item and the server supplied the wording. **Local search** marks a fallback. Simple actions can run locally without a badge. Eligible messages and limited menu context may go to the model provider. Leave out private details.

## Run locally

Install Python 3.13 and use a dedicated PostgreSQL database. Download and extract the [official v1 dataset](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip). From the repository root in PowerShell, run the following.

```powershell
Set-Location backend
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Set `DATABASE_URL` in the private `backend/.env` using [the example](backend/.env.example). Add `GROQ_API_KEY` there for model-assisted suggestions. Without it, local search and checkout still work. Point `$dataset` to the extracted JSON files.

```powershell
$dataset = "C:\projects\twiggy_genie_v1"
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m app.scripts.seed_dataset "$dataset"
.\.venv\Scripts\python.exe -m app.scripts.seed_dataset "$dataset" --apply
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8001
```

Open [Genie](http://127.0.0.1:8001/), [Swagger](http://127.0.0.1:8001/docs) or [database health](http://127.0.0.1:8001/health/db). The first seed command validates the files. Repeating `--apply` skips unchanged records. The browser needs no separate build.

## Official v1 intent evaluations

| Run | Passed | Violations detected | Avg. tool calls | Mean latency | P95 | Model cost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Current local planner](backend/evals/results/phase14.json) | 35/40 (87.5%) | 0 | 3.625 | 126.61 ms | 269.14 ms | US$0 |
| [Earlier hosted AI run](backend/evals/results/live25.json) | 16/25 (64%) | 0 | 2.4 | 1,377.05 ms | 2,427.62 ms | Unknown |

The local run exercised all 40 intents through FastAPI, MCP and seeded PostgreSQL, including simulated checkout and rollback. The hosted run used the first 25 intents on [an earlier build](https://github.com/bizcodz/twiggy-genie/commit/61a552e058f9bdc28a1fe9b1df178fe2ce0cb61b) and declined checkout. It did not record provider token usage. The hosted score predates the latest search fixes. We have not rerun the full hosted suite.

**What failed.** Five local requests needed dishes or open restaurants unavailable in the requested city. A separate regression reproduced a model suggestion that narrowed a search too far. Genie now retries the catalogue search without inferred hints while keeping explicit restrictions. [Scoring, misses and historical reports](docs/guide.md#evaluation-method).

From `backend`, run these checks against a migrated, seeded **test database**. The default evaluation makes no paid model calls.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "integration_*.py"
.\.venv\Scripts\python.exe -m evals.run "$dataset" --output eval-local.json
```

The evaluator returns 0 for a perfect run, 1 for missed tasks and 2 for a detected violation. Use a new output filename for each run. [Test and deployment guide](docs/guide.md) · [Evaluation code](backend/evals) · [Voice checks](scripts/test_voice.mjs)

## AI usage log

| Date (IST) | Assistance |
| --- | --- |
| 23–25 Dec 2026 | ChatGPT and Codex assisted with design, data exploration, database models, authentication, catalogue search and tests. |
| 26 Dec | Codex implemented and tested the cart, checkout, simulator, MCP tools, Genie chat and browser interface. |
| 27 Dec | Codex helped deploy, evaluate, debug conversation failures and improve language, voice, search limits and documentation. |

[Detailed AI usage log](docs/guide.md#ai-usage-log) · [Asset credits](frontend/assets/NOTICE.txt)
