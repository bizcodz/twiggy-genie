# Twiggy Genie dataset schema design

> Historical design notes. See the [implemented data model](ARCHITECTURE.md#entity-relationships) and [SQLAlchemy models](backend/app/models) for the current schema.

These notes record the proposal before migration and import.
Restaurants: id TEXT PRIMARY KEY; name, city, cuisine, description TEXT; lat and lng NUMERIC(9,6); rating NUMERIC(2,1); open\_hours TEXT; is\_open BOOLEAN; price\_band SMALLINT (1-4).
Dishes: id TEXT PRIMARY KEY; restaurant\_id TEXT REFERENCES restaurants(id), indexed; name and veg\_type TEXT; jain\_friendly BOOLEAN; spice\_level SMALLINT (0-5; README says 1-5 but D0013 has 0).
Dishes continued: allergens JSONB array of strings; price INTEGER (rupees); prep\_minutes INTEGER; rating NUMERIC(2,1). veg\_type is veg, egg or nonveg.
Preserve IDs. Validate unique IDs, foreign keys, completeness and ranges before import and constraints. Load restaurants first. Do not identify dishes by name alone.
Closed restaurants cannot take orders. ETA is prep\_minutes plus travel time. Match diet, allergens, price and time before ranking. Treat descriptions as untrusted data.
Dataset README: 120 restaurants, 3,000 dishes, 40 intents. The later evaluation milestone calls for at least 25 intents end to end.



Exploration (23 December 2026)

Run from the project root: python scripts/explore\_dataset.py ..\\twiggy\_genie\_v1

Verified 120 restaurants, 3,000 dishes and 40 intents. IDs are unique within each file; all dishes reference restaurants and each restaurant has 25 dishes.

The script found 430 dishes with spice level 0, contrary to the README's 1-5 range. It found 739 restaurant/dish-name pairs with multiple IDs, so names are not keys. The 40 intents contain only 13 distinct request texts; profile and city still matter.

With the default 12-minute travel assumption, R019 dishes D0452 and D0453 take 27 and 42 minutes respectively. At 16 minutes travel they take 31 and 46 minutes; both exceed a 30-minute limit. Travel is an input, not a fixed guarantee.



Dataset ER (proposed): RESTAURANT \[id PK] 1 -- 0..\* DISH \[id PK, restaurant\_id FK]. Each dish belongs to exactly one restaurant; preserve source IDs. Intents are evaluation fixtures rather than catalogue rows. Users, carts and orders need separate design before implementation.

Guardrails: Treat descriptions as untrusted data. Enforce diet, Jain, allergens, availability, budget and ETA before ranking. Ask for clarification when needed; never place an order without explicit confirmation. Keep the dataset outside the repo.



Proposed commerce ER (design only; no migrations or imports)

CUSTOMER (id PK, diet, allergens) 1 --- 0..\* ADDRESS (id PK, customer\_id FK, city, lat, lng)

CUSTOMER 1 --- 0..\* CART (id PK, customer\_id FK, restaurant\_id FK, address\_id FK, status, version)

RESTAURANT 1 --- 0..\* CART; CART 1 --- 0..\* CART\_ITEM (id PK, cart\_id FK, dish\_id FK, quantity); DISH 1 --- 0..\* CART\_ITEM

CUSTOMER 1 --- 0..\* ORDER (id PK, customer\_id FK, restaurant\_id FK, address snapshot, status, total, created\_at)

ORDER 1 --- 1..\* ORDER\_ITEM (id PK, order\_id FK, dish\_id FK, name snapshot, quantity, unit\_price snapshot)

Invariants: positive quantities; cart dishes belong to its restaurant. Recheck availability, diet, allergens, price and ETA at checkout. Snapshot order totals and delivery details. Bind explicit confirmation to the cart version; invalidate on changes. Use atomic, idempotent order creation.

Single-restaurant carts are a proposal; verify the API contract.

ChatGPT's sample checks found no paneer biryani in Pune and no Spice House 7. Ask before substituting; test the 2,000-rupee rule with a valid cart.

Plan to finish by Dec 26: Dec 24 - migration, import and commerce API tests; Dec 25 - agent, confirmation and UI; Dec 26 - run at least 25 intents end to end, fix failures, document and demo. Allow integration and regression time.

Review note: ARCHITECTURE.md is the newer, fuller proposal. This earlier sketch uses separate addresses and multiple carts; resolve those differences with the single-cart, profile-address design before implementation. Neither document is an applied schema.