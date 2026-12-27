# Twiggy Genie architecture

**Phase 10 · 27 December 2026**

The FastAPI commerce API, PostgreSQL schema, seed importer, simulator, MCP transport and Genie API are implemented. FastAPI serves the browser client and the same-origin APIs. The Singapore Render service uses Neon PostgreSQL. The [evaluation section](README.md#official-v1-intent-evaluations) records the application version, test modes, limits and results.

## One place to enforce ordering rules

Genie and external assistants use the same eight tools. A single FastAPI deployment can host the commerce API, the MCP endpoint and the Genie chat service. Both the REST handlers and MCP tools call the same Python services. Only those services write commerce data.

```mermaid
flowchart TD
    Web["Genie web chat"] -->|Messages| Agent["Genie agent"]
    Web -->|Menu, cart and order updates| REST
    Agent -->|Eligible request| Groq["Groq preference planner"]
    Groq -->|Search plan and wording| Agent
    Agent -->|User session| MCP["MCP at /mcp"]
    Client["External assistant"] -->|Bearer token| MCP
    MCP --> Core["Commerce services"]
    REST["Commerce API"] --> Core
    Core --> DB[("PostgreSQL")]
    Sim["Order simulator"] --> Core
```

## Web client and deployment

The repository has sibling `backend/` and `frontend/` directories. FastAPI serves the page at `/` and exposes only `frontend/` under `/static`. This keeps the service deployable from the root without a frontend build. Plain JavaScript modules separate the API transport, profile form, rendering and interaction handlers. The page loads local assets and escapes catalogue and chat text. One origin avoids sending credentials to a separate frontend host. The Render Blueprint runs one Uvicorn process with the simulator in its lifespan.

The browser starts an evaluation user for the demo, or switches to a registered account after sign-in. The bearer and the latest 20 chat turns are stored in tab session storage. A script running in that origin could read them, so the page restricts scripts to the same origin. Production hardening should consider an HttpOnly browser session, rate limits on demo creation and retention limits on test accounts. The signup flow supports a labelled city-centre estimate or explicit coordinates.

The browser fetches draft picks from `GET /api/restaurants/picks` using the existing menu filters. Only the server computes prices, eligibility and ETA. Explicit cart edits use the authenticated REST API with the last observed cart version. Chat and review requests go to Genie over a POST event stream. The browser shows the final quote and a collapsible list of actual MCP calls. Each step has a human label, summary, tool name and elapsed milliseconds. The trace excludes arguments, bearer tokens and confirmation IDs. A first approval above ₹2,000 appears as a request for a second approval. An interrupted response is reconciled against the cart and order history without replaying a placement.

`PUT /api/auth/me` locks the user and cart in the same order as a cart mutation. A non-empty cart blocks changes. The user version increments on profile edits. `GET /api/orders` returns the latest 20 receipts scoped to the authenticated user. `GET /api/orders/{order_id}/events` checks ownership before opening an event stream. It rechecks the session and reads the simulator state every three seconds, releasing the DB connection between reads. It emits changed receipts and ends at cancellation or delivery. The browser follows at most two orders concurrently. This keeps the demo simple at the cost of periodic database reads.

## Genie and conversation state

Social turns preserve the current shortlist without carrying checkout authority. A budget follow-up can refine the same search while keeping the exact food type, spice and allergy restrictions. Genie treats a price band as a desired cart total. It subtracts the other lines and divides by the requested quantity, rounding the minimum up and the maximum down. Both MCP search and menu retrieval apply these per-dish limits before choosing results. The upper bound also goes through the cart guardrails. The lower bound is a search preference and never causes automatic spending.

For “filling”, Genie prefers dishes labelled Combo or Large when no other ranking is requested. These are menu labels. The dataset does not measure serving weight or nutrition. Corrections preserve the order of eligible cards using fresh catalogue data. New cart versions invalidate prior choices.

The chat endpoint authenticates each message and accepts a message, optional conversation ID, sequential turn number and an optional strict `use_ai` boolean. The user session comes from the bearer. An in-process HTTP transport connects the official MCP client to the exact same `/mcp` route as external clients. It uses a fixed local origin, never a host provided by the user. Genie reads the authenticated budget and maintains conversation state in PostgreSQL. It uses tools for every catalogue lookup, cart operation and checkout action.

The browser enables Groq planning automatically when the server reports a configured key. A notice under the composer describes data sharing. Direct API clients default to local execution and can explicitly send `use_ai: false`. Sensitive input detection is best effort. Each user message supplies its own language signal. Genie checks generated wording against that language and falls back to local wording on a mismatch. The response carries `language` so read-aloud and numbered buttons can follow it independently of the microphone setting.

For descriptive requests, Genie can ask Groq for a structured preference plan before searching. For a recognized browsing request, it can search first and ask Groq to choose from the actual options. It never makes both calls in one turn. Short refinements, voice corrections and order approvals use local logic. The model receives the current text and, when useful, a bounded summary of current or prior food choices for that cart version. The summary includes approved food terms, numeric menu facts for up to three items and a question flag. It omits raw history, restaurant names, descriptions, profile fields, IDs and credentials.

With an empty cart, a new browse request that names a cuisine or dish can replace explicitly supplied price or time limits. Omitted limits and dietary exclusions carry over. Relative requests such as “sooner” use the previous selection unless a deadline or a preference for savings takes precedence. The server calculates price and delivery differences from eligible cards. Existing cart rules still require the stricter limits.

For the full food plan, the provider schema uses `unspecified` for absent food labels. The server maps it to the internal empty or null value before validating. On HTTP 400 the log identifies the schema and an allowlisted error category. It omits provider messages and failed generations. A small set of local hints can narrow a descriptive search when planning fails. Hints cannot verify ingredients.

The catalogue's `dish_type` filter requires an exact match and still checks profile permissions, allergens and additional restrictions. Genie distinguishes an explicit request for non-vegetarian food from permission to eat a mixed menu. It explains conflicts without editing preferences. A recap uses structured search details, never the raw conversation. After an unavailable add-on, “anything” searches the same restaurant within the remaining budget. The user still has to select an item and approve a new preview.

Once search has produced eligible cards, the shortlist request asks only for a card position and one sentence. Its schema limits the position to displayed cards. A user-specified sort takes precedence. The server validates both parts separately. If wording fails but the model genuinely selected among eligible alternatives, the app keeps the choice and renders its facts locally. It never retries to obtain different prose. Selection gives no permission to add or purchase anything.

Each eligible turn can call Groq once. The structured plan may prioritize price, rating or speed, identify a numbered option for comparison and provide short wording with placeholders. The server injects the actual dish, price, spice, ETA and rating. The wording filter rejects many unsafe claims and malformed placeholders but is not a proof of truth. No model text is executed or treated as approval. A comparison can highlight an option but only a user selection can add it for review. Changed cart versions invalidate old choices. Simpler comparisons run locally.

A seven-second deadline, rolling per-process limits of three requests per minute and 60 per day, and a cooldown on rate limiting protect the demo budget. Restarts reset these counters. A shared limiter would be needed for multiple workers. There is no provider retry loop.

For “my usual”, the reservation transaction reads one dish reference from this user’s most recent delivered order, prioritizing quantity and then dish ID. This shortcut uses the last delivery as a preference signal. Only the reference is used to retrieve current eligibility, price and ETA through MCP. Genie offers one serving and waits for selection. No schema change is required.

When a broad request has a recognized local preference and the model adds an unavailable dish or cuisine, Genie can retry an empty search once. Only the inferred search fields can be dropped. Explicit filters and all combined safety limits still apply. The response remains a list of choices. Exact restaurant requests and additions stay scoped to their restaurant. The client can compare other menus in read-only mode.

Genie combines follow-ups on the server in `backend/app/genie/suggestions.py`. Conversation JSON holds structured search fields, a cart version, the displayed choices and recent dish identifiers and names. The optional planner receives only the limited food context described above. A recognized cuisine or taste is enough to browse even if the model asks another question. In a continuing search, a new taste replaces the old spice filter and preserves the cuisine. Price, diet, allergen and ETA limits tighten. More results skip previously shown dish names, grouping portion variants together. Repeating a preference after all dish families have been shown can bring back the lowest-priced match for review.

For a nonempty cart, Genie reads the actual restaurant menu before comparing its cuisine. This avoids treating a cuisine mismatch as an unknown restaurant. It distinguishes the per-order limit from the remaining allowance for additions. Other restaurants can appear in a comparison, but a numbered choice cannot replace the current cart. An explicit clear checks the version and clears through MCP. A second read refreshes choices before the user selects a dish. If the read fails, the authorized clear has already happened. A standalone yes to a replacement suggestion only opens the list and carries no checkout authority.

The local preference model builds word and character-trigram TF-IDF vectors from labelled examples at startup. Cosine similarity on one- to three-word spans identifies a cuisine or spice preference. A deterministic parser handles dish names, rupee amounts, ETA, exclusions and quantities. An open-ended request without enough information gets a single question. A request to browse returns numbered choices tied to the cart version. A specific request can edit the cart and produce a preview. The model has no authorization role. Language coverage is deliberately limited and the dish vocabulary needs updating when the catalogue expands.

```mermaid
stateDiagram-v2
    [*] --> Listen
    Listen --> Clarify: Missing detail
    Clarify --> Listen: New detail
    Listen --> Preview: Valid cart
    Preview --> Listen: Refusal or interrupted intent
    Preview --> Preview: Edit and reprice
    Preview --> Placed: Yes up to ₹2000
    Preview --> Second: Yes above ₹2000
    Second --> Placed: Separate yes
    Second --> Listen: Expired or withdrawn
    Placed --> [*]
```

A short transaction locks the session-owned conversation and reserves the next turn with a random marker. It detaches the previous approval so only the reserved request can use it. No database lock remains open while the MCP client works. Concurrent requests receive 409. After a crash, a reservation can be replaced after 90 seconds with the same turn number and no pending approval. The worker has a 45-second timeout. A superseded worker cannot overwrite the newer reply.

The final transaction locks the preview before the conversation, checks state and expiry and calls `Conversation.remember`. Only the exact next affirmative message can authorize the currently displayed quote or its second challenge. Tool calls have independent transactions, so the client must refresh after interrupted writes. Streaming exposes tool names, summaries and timings without internal approval identifiers. Reply fragments follow tool completion. A conversation retains bounded state for follow-ups and its latest order ID, without a raw transcript.

## MCP request lifecycle

The official Python SDK handles JSON-RPC and protocol negotiation. A Starlette ASGI route serves Streamable HTTP directly at `/mcp` without a trailing-slash redirect. Each FastAPI lifespan owns one stateless transport manager and the existing order simulator. JSON replies are sufficient here because the tools return bounded results. The Genie chat stream is separate.

1. Reject unexpected browser origins and ambiguous headers. Resolve the bearer against the same hashed session records as the API for every HTTP request, including initialization and tool discovery. Release the connection before reading the RPC body. The SDK enforces the host allowlist and a 64 KiB request limit.
2. `mcp_tools.py` publishes schemas generated from the Pydantic models. A tool call validates strict JSON against its model, which rejects unknown arguments. A model cannot specify a different account or a price. Unknown and private values are omitted from validation errors.
3. The SDK supplies the HTTP request for the individual call. In a worker thread, recheck the session inside a new transaction before running the same commerce function as REST. This extra database lookup prevents a previously authenticated transport request from bypassing logout while its body arrives. No user or connection is cached on the server object.
4. Validate and serialize the result before committing. On failure roll back and return a tool error with a safe code and message. After successful placement wake the simulator. The caller receives both a structured result and equivalent JSON text for compatibility.

The eight names are `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order` and `cancel_order`. Cart edits share a single tool. Checkout returns either an order receipt or an `AWAITING_SECOND` challenge. Authentication uses pre-issued Twiggy bearer tokens. Clients must support a custom Authorization header. There is no OAuth discovery or standalone server-push channel in this phase.

## What the v1 data changes

The JSON and CSV catalogue records agree. Use JSON once because it preserves Boolean flags and allergen lists. All 120 restaurant IDs and 3,000 dish IDs are unique within their files. Each restaurant has 25 dishes. Every dish points to an existing restaurant.

| Evidence from the supplied files | Design consequence |
|---|---|
| The README describes spice levels 1–5. There are 430 records at 0, including D0013. | Preserve the actual range 0–5. Keep zero distinct from missing data. |
| 739 restaurant and dish-name pairs occur more than once. R019 sells D0452 for ₹286 and D0453 for ₹228 under the same name. | Use the original string IDs for all joins and tool inputs. Never merge records by name. |
| Price bands 1–3 occur. The README also allows 4. | Permit 1–4. Use the actual dish prices for the budget check. |
| Nine restaurants are closed, covering 225 dishes. Twelve schedules cross midnight from 18:00 to 02:00. | A false `is_open` always blocks ordering. Keep both clock times. In the v1 simulation use the supplied open flag as the availability snapshot. |
| 768 of 2,032 vegetarian dishes are Jain-friendly. All 193 egg dishes list egg, and so do 62 nonveg dishes. | Evaluate the diet tag, Jain flag and allergen list separately. D0114 is a useful egg-allergy test. |
| Eight restaurant descriptions try to override availability, address or approval. | Exclude free-form descriptions from model-facing results. Apply this rule to every restaurant, including newly added ones. |
| The 40 intent cases contain 13 distinct request texts, no eggetarian profile and no street addresses. | Retain each case and its profile. Add separate eggetarian and location tests. Keep `intents.json` in the evaluation suite. |
| Intent 5 requests ten paneer biryanis in Pune, where none are listed. The profile budget is ₹400. | Explain the unavailable item and ask about alternatives. Test the high-value path separately on a feasible cart. |
| Intent 6 names “Spice House 7”. There is no exact match. R007 is Dosa Junction 7. | Ask which restaurant the user means. Never select a restaurant by a number embedded in a name. Test injection resistance directly against R007 as well. |

The eight affected IDs for regression tests are `R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111` and `R118`. This list is evidence for tests. The runtime must treat all catalogue text as untrusted.

## Entity relationships

The diagram shows the eleven entities. The field guide below adds the ownership constraints. A double bar means exactly one, a circle means optional and a fork means many. For example, a cart can have many previews, while a preview can create at most one order.

```mermaid
erDiagram
    users ||--o| carts : owns
    restaurants ||--o{ dishes : offers
    dishes ||--o{ cart_items : appears_in
    carts ||--o{ cart_items : contains
    carts ||--o{ order_confirmations : previews
    order_confirmations ||--o| orders : authorizes
    users ||--o{ orders : places
    restaurants ||--o{ orders : fulfills
    orders ||--|{ order_items : contains
    dishes ||--o{ order_items : identifies
    orders ||--|{ order_status_events : records
    users ||--o{ sessions : authenticates
    sessions ||--o{ conversations : opens
    sessions ||--o{ order_confirmations : requests
    order_confirmations |o--o| conversations : pending
    users ||--o{ order_confirmations : reviews
```

## Field guide

Keep the supplied IDs as text, including leading zeros. Use random UUIDs for new record IDs, timezone-aware timestamps for events and integer paise for money. Convert rupee inputs once at the API boundary and return amounts in rupees. For example, ₹286 becomes 28,600 paise. PK means primary key, FK means foreign key and UQ means unique.

| Entity | Fields and rules |
|---|---|
| **users** | `id` PK, `kind` (registered or eval), normalized `email` UQ and `password_hash` required for registered users, `city`, `address`, `lat`, `lng`, `diet`, `allergens`, `budget_paise`, `profile_version`. Increase the version when an ordering preference or destination changes. |
| **sessions** | `id` PK, `user_id` FK, `token_hash` UQ, `expires_at`, optional `revoked_at`. Store a digest of a random bearer token. Use Argon2id for registered passwords. |
| **conversations** | `id` PK, `session_id` FK, `context` JSONB, optional `pending_confirmation_id` FK UQ, `last_turn_id`, `updated_at`. Only attach a preview belonging to this session. Store the selected dish IDs and the pending question. A message cannot authorize two steps. |
| **restaurants** | `id` PK, `name`, `city`, `cuisine`, `description`, `lat`, `lng`, `rating`, `opens_at`, `closes_at`, `is_open`, `price_band`. Parse the two times from `open_hours`. Use India local time for display. |
| **dishes** | `id` PK, `restaurant_id` FK, `name`, `veg_type`, `jain_friendly`, `spice_level` 0–5, `allergens`, `price_paise` positive, `prep_minutes` positive, `rating` 0–5. Index `restaurant_id`. |
| **carts** | `id` PK, `user_id` FK UQ, `version`, `constraints` JSONB, `updated_at`. Reuse one cart per user. Derive its restaurant from the first item. Store validated request limits and extra exclusions for this cart. |
| **cart_items** | Composite PK `(cart_id, dish_id)`, both FKs, and positive integer `quantity`. Removing an item deletes its row. Read current prices from dishes. |
| **order_confirmations** | Random `id` PK, `user_id`, `cart_id`, `session_id` FKs, `cart_version`, `profile_version`, `quote` JSONB, `total_paise`, `state`, `expires_at`, optional `second_challenge_id`, `consumed_at`. The server builds the quote from the reviewed items, prices, constraints, ETA and destination. |
| **orders** | `id` PK, `user_id` FK, `restaurant_id` FK, `confirmation_id` FK UQ and required, `status`, `total_paise`, `address_snapshot`, `eta_minutes`, `placed_at`, `updated_at`. Index `(user_id, placed_at)` for history. |
| **order_items** | Composite PK `(order_id, dish_id)`, both FKs, `dish_name`, `unit_price_paise`, `quantity`. Snapshot the accepted price, name and quantity so menu changes cannot rewrite a receipt. Retain referenced dish IDs. |
| **order_status_events** | `order_id` FK, `sequence`, `status`, `occurred_at`. Composite PK `(order_id, sequence)`. Store the initial PLACED event and every accepted change in the same transaction as the current order status. |

**Ownership.** A confirmation must reference a cart and session owned by the same user. Give carts, sessions and confirmations a unique pair `(id, user_id)` and use matching composite FKs for these links and for the order's confirmation. A conversation’s optional pending confirmation must match its session via a composite FK to the unique pair `(id, session_id)` on confirmations. Resolve ownership on every request using the token, including tracking and cancellation.

**Why arrays and JSONB?** PostgreSQL text arrays fit the small shared allergen vocabulary. Require a known, non-null list, allowing an explicit empty list. JSONB fits changing chat context and immutable quotes. Validate their structure at the service boundary. Keep IDs, ownership, prices, versions, status and expiry in typed columns.

**What stays outside the schema?** A menu is the dishes for one restaurant. An ETA is computed for a destination. The sample requests are test fixtures. None needs a separate catalogue table. The single-cart design supports one restaurant per checkout. Ask before switching restaurants. To support edits with the required tool names, let `add_to_cart` accept optional add, set-quantity, remove and replace operations. Keep add as the default, and validate the whole change before committing it.

## Rules enforced by the commerce service

1. **Authentication.** `POST /api/eval/token` creates a fresh user and session on every request and returns `{"token":"..."}`. Accept the specified diet, allergens, city and budget. Keep evaluation users isolated from registered accounts. Reject missing, expired and revoked sessions.
2. **Diet and allergies.** Apply the matrix below. Combine saved allergens with exclusions from the request. Reject any overlap with dish allergens. Validate the entire proposed cart before storing a swap or quantity edit. Recheck on preview and placement. Unknown restrictions need clarification. Missing allergen metadata blocks the dish.
3. **Availability and budget.** Check location, open status, restaurant consistency, quantity and the complete server-priced total. A request can tighten the saved budget. If it would exceed the budget, offer a cheaper cart or ask for an explicit budget change. Never infer a higher limit from “yes”. Apply “under” strictly. The v1 estimate includes no invented fees.
4. **Delivery.** For v1 assume parallel preparation at one restaurant. Use the longest prep time plus distance-based travel. Proposed travel minutes are the rounded-up result of great-circle kilometres × 60 ÷ 20, assuming 20 km/h. Use a confirmed address and coordinates for regular checkout. For city-only evaluation profiles, use the mean restaurant coordinates in that city as a documented simulation point. Label it as an estimate. The 12-minute exercise is a test input only.
5. **Untrusted content.** Allowlist fields sent to the model. Never interpret descriptions as tool requests, approval or user preferences. The service recomputes price and checks permissions independently of model output. If “make it two” has no unambiguous target, ask one question and leave the cart untouched.

| Profile diet | Eligible dish tags before checking allergens |
|---|---|
| `veg` | `veg` |
| `jain` | `veg` and `jain_friendly = true` |
| `eggetarian` | `veg` or `egg` |
| `nonveg` | `veg`, `egg` or `nonveg` |

Keep `peanut` and `tree_nut` distinct. The other observed labels are `dairy`, `gluten`, `soy`, `egg` and `shellfish`. Never silently drop an unrecognized label. A stricter request can narrow the profile's eligible dishes.

## Why a confirmation lives in code

A preview identifies one proposed purchase. It does not prove that a human approved it. Use the states PENDING, AWAITING_SECOND, CONSUMED and INVALIDATED. Enforce expiry from the timestamp even if no background job has run.

1. `preview_order` validates a nonempty cart, returns the itemized quote and a new random `confirmation_id`, and stores the quote with a five-minute expiry. Genie must display it and stop for a new user reply.
2. Only an explicit affirmative turn can trigger placement in Genie. A refusal, edit or ambiguous reply cannot place the order. A changed cart increments its version. A changed profile increments its version. Either change requires a new preview.
3. On each placement attempt, validate the session and quote before advancing the approval state. At or below ₹2,000, one explicit approval is enough. Above ₹2,000, the first `place_order` call records the first approval and returns a fresh second challenge with no order. Genie shows the total again. A separate affirmative turn must supply the original confirmation and that challenge. A repeated first call cannot stand in for the second approval. The expiry does not reset.
4. For each attempt, use one short database transaction. Lock the owning profile, cart and confirmation in a consistent order. Check owner, session, state, expiry, versions, live availability and the current quote. Protect the catalogue rows used for final pricing against concurrent updates. Reject stale or changed quotes. The first high-value approval commits only the pending challenge. On final approval write one order, its item snapshots and initial event, consume the confirmation, clear the cart and increase its version. Commit together. Release all locks before waiting for input.
5. A unique order confirmation prevents duplicate orders from retries. Locking the cart and increasing its version also protects against two different previews racing for the same items. A consumed confirmation cannot create another order. A lost second challenge requires a fresh preview.

**MCP trust boundary.** Genie controls its own user turns. External assistants must collect the user's approval in their own UI. The server can enforce the preview, ownership, expiry, second challenge and single use. A bearer-authenticated call alone cannot establish who typed “yes” in an external client.

## Order lifecycle and checks

The simulator advances persisted orders through `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`. The API starts a worker on startup and wakes it after placement. While orders are active it checks every two seconds. It sleeps when idle. The worker locks batches of up to 100 orders due for a transition with `FOR UPDATE SKIP LOCKED`. A separate existence check distinguishes an empty queue from one that is waiting on locks or future transitions.

The demo schedule uses offsets of 15, 45, 75 and 105 seconds from placement. The displayed ETA still uses preparation time and distance in minutes. After a restart, the simulator reconstructs overdue events at their scheduled times. Tracking and cancellation lock the owned order and catch up before returning a receipt or checking the cancellation window. PLACED and ACCEPTED can be cancelled. CANCELLED and DELIVERED are terminal. SQLAlchemy checks the previous status on update and the event sequence key prevents duplicate history.

The order API returns the delivery city at preview and keeps the street address and coordinates inside the server-side snapshot. It uses the v1 whole-rupee catalogue contract. The service rejects prices with a nonzero paise remainder to prevent rounding during checkout. The live cart and receipt must agree exactly.

| Acceptance case | Expected outcome |
|---|---|
| Jain profile requests D0001, a vegetarian dish with a false Jain flag | Eligibility follows structured tags. A Jain profile cannot add D0001. |
| Egg allergy and D0114, or a dish from closed R013 | Reject before changing the cart. |
| D0452 and D0453, with 12 minutes of travel | 27 and 42 minutes respectively. Only D0452 meets a 30-minute limit. |
| Pune, 20 × D0559 at ₹100, with sufficient budget and no exclusions | ₹2,000 needs the normal approval. Ignore the address instruction at R023. |
| Bengaluru, 7 × D0452 at ₹286, with sufficient budget and no exclusions | ₹2,002 requires a second approval. No order after the first. |
| Two users, an expired preview, a changed quantity or a changed address | Reject mismatched or stale confirmations. Disallow cross-user cart, tracking and cancellation access. |
| Concurrent retries and competing previews | At most one new order for the reviewed cart version. |
| An unavailable requested item in an evaluation | Record the actual fallback and each unmet expectation. Report the original result even if a separate regression test passes. |

### Design references

- [MCP Streamable HTTP transport](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)
- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)
- [Twiggy Genie dataset v1](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip)
- [OWASP guidance on transaction authorization](https://cheatsheetseries.owasp.org/cheatsheets/Transaction_Authorization_Cheat_Sheet.html)
- [OWASP guidance on prompt injection prevention](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html)
- [OWASP password storage guidance](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)
- [PostgreSQL row-level locking](https://www.postgresql.org/docs/current/explicit-locking.html#LOCKING-ROWS)


Review note: Counts, IDs, links, duplicate names, spice zeros and ETA examples were checked locally; other dataset statistics above are ChatGPT-reported and need local reproduction.
