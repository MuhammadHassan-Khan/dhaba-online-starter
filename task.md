# Task Breakdown & Weights — Dhaba Express Online

> Five implementation tasks covering all 7 milestones of `specs.md` / `plan.md`. Each task ends with its tests passing and **one commit + push to GitHub**.

**Total: 100% implementation weight** (plus optional bonus up to +10). The course marking rubric is mapped at the bottom.

---

## Task 1 — Foundation: Settings, Database & Start-up
**Weight: 15%** · Milestone 1 · **Files:** `app/config.py`, `app/database.py`, `app/main.py`

**Description:** Make the app start, read validated `.env` settings, create its SQLite tables and seed the menu once, serve one session per request, answer `/health`, log every request with its duration, and convert all our custom errors into clean JSON.

**Subtasks**
1. Copy `.env.example` → `.env`, generate a 64-char `SECRET_KEY`, change `STAFF_PASSWORD`.
2. Complete `Settings` in `config.py` with all fields and `Field` constraints.
3. Implement `init_db()` (create folder, `create_all`, seed `MENU` if empty, log) and `get_session()` (`yield` + automatic close) in `database.py`.
4. Add `@app.middleware("http")` (`X-Process-Time` + INFO log), `@app.exception_handler(DhabaError)`, and `GET /health` in `main.py`.

**Acceptance:** app starts with `uv run fastapi dev`; `/health` → `{"status":"ok","app":"Dhaba Express Online"}`; `X-Process-Time` on responses; `uv run pytest tests/test_1_setup.py -x` passes.

**Commit:** `M1: settings, database, middleware, error handler and health`

---

## Task 2 — Public Schemas & Menu API
**Weight: 15%** · Milestones 2 & 3 · **Files:** `app/schemas.py`, `app/routers/menu.py`

**Description:** Define the public face of the API (everything that comes in and goes out) and expose the first real endpoints: a filterable menu and single-dish lookup.

**Subtasks**
1. Complete all Pydantic models in `schemas.py`: constraints, `"before"` strip/lowercase validators, `no_repeated_dishes`, `extra="forbid"` on `MenuFilter`, `from_attributes=True` on outputs, computed `item_count`.
2. Implement `GET /menu` with `Annotated[MenuFilter, Query()]`, only available dishes, sorted by name, optional `.where()` filters.
3. Implement `GET /menu/{dish_id}` with `Path(ge=1)` and `404` for missing/unavailable dishes.

**Acceptance:** `uv run pytest tests/test_2_schemas.py -x` and `uv run pytest tests/test_3_menu.py -x` pass; no table object or `available` field leaks.

**Commit:** `M2-M3: Pydantic schemas and menu endpoints`

---

## Task 3 — Accounts & Security
**Weight: 20%** · Milestone 4 · **Files:** `app/security.py`, `app/routers/auth.py`

**Description:** Add customer registration, Argon2-hashed passwords, OAuth2/JWT login, the logged-in-user dependency chain, staff-only protection, and one-time staff account creation.

**Subtasks**
1. Implement `hash_password`, `verify_password`, and `authenticate` with `DUMMY_HASH` (same time and error for unknown user and wrong password).
2. Implement `create_access_token` (`sub`, `exp`), `get_current_user` (single 401), `require_staff` (403), `ensure_staff_account` (lifespan).
3. Implement `POST /auth/register` (201 / `409 UsernameTaken`), `POST /auth/token` (OAuth2 form), `GET /auth/me`.

**Acceptance:** `uv run pytest tests/test_4_auth.py -x` passes (including SQL-injection username and expired-token tests); `/docs` Authorize button works.

**Commit:** `M4: Argon2 passwords, JWT auth and staff role`

---

## Task 4 — Orders & Background Kitchen
**Weight: 30%** · Milestones 5 & 6 · **Files:** `app/routers/orders.py` (orders part), `app/services.py`, `app/kitchen.py`, `app/routers/kitchen.py`

**Description:** Build the core business flow: placing/listing/reading/cancelling orders with DB-owned prices and strict ownership, then the asynchronous kitchen with weather-based delivery time, retried payments, and a two-stove concurrency limit.

**Subtasks**
1. `get_owned_order` → `OwnedOrder` (404 for other people's orders), `POST /orders` (one query for dishes, `BadOrder` on unknown/sold out, DB prices), `GET /orders` (own, newest first, filters), `GET /orders/{id}`, `POST /orders/{id}/cancel` (conditional update, `409 CannotCancel`).
2. `weather_client` lifespan dependency; `delivery_minutes()` (rain 50 / else 30 / error 30 + WARNING).
3. `take_payment()` with `@retry(times=3, on=PaymentFailed)` and `asyncio.timeout`.
4. `process_order()` (catch `PaymentFailed` locally; `paid → cooking → delivered`) and `process_all()` (`TaskGroup` + `Semaphore(STOVES)`).
5. `POST /kitchen/cook` → `202 CookStarted` with `BackgroundTasks`.

**Acceptance:** `uv run pytest tests/test_5_orders.py -x` and `uv run pytest tests/test_6_kitchen.py -x` pass; forged client prices ignored; never more than `STOVES` dishes cooking.

**Commit:** `M5-M6: orders, weather, payment retries and background kitchen`

---

## Task 5 — Live Status, Sales Report & Final Verification
**Weight: 20%** · Milestone 7 + delivery · **Files:** `app/routers/orders.py` (SSE part), `app/routers/reports.py`

**Description:** Bring the web page to life with a Server-Sent Events status stream, give staff their sales report, and verify the whole application end-to-end.

**Subtasks**
1. `GET /orders/{order_id}/events` using `current_status()` with a fresh session per poll, emitting `StatusEvent` only on change, ending at `FINAL_STATUSES` or `EVENTS_MAX_SECONDS`.
2. `GET /reports/sales`: `orders`, sorted `by_status`, `revenue` (delivered only), `best_seller`.
3. Run the full test suite, fix anything failing, and demo in two browser windows (customer + staff): register → order → cook → live statuses → report.
4. Check `.env`, `db/`, `logs/` are not in GitHub; write/confirm README run instructions and capture screenshots or a short video.

**Acceptance:** `uv run pytest` → **67 passed**; complete order visible on the web page from `placed` to `delivered` (or `failed`); report matches delivered revenue.

**Commit:** `M7: SSE live status, sales report and full verification`

---

## Optional Bonus (+10%)
Pick one idea with its own test: staff `POST`/`PATCH /menu`, dish photos with `UploadFile`, lock account for 1 minute after 5 wrong passwords, WebSocket customer–kitchen chat, menu as an MCP tool (`app.mcp()`), Docker / Vercel + Neon Postgres, refresh tokens.

**Chosen & done:** staff `POST`/`PATCH /menu` (+8 tests in `tests/test_8_bonus_menu.py`, commit `5f3c142`) **and** Vercel deployment (commit `95b1aed`).

---

## Weight ↔ Course Marking Rubric

| Our task(s) | Weight | Rubric part | Marks |
|---|---|---|---|
| Task 1 + Task 2 + Task 5 (end-to-end) | 35% | It works (67 tests + full flow) | 35 |
| Task 2 + Task 1 (schemas, status codes, errors) | 15% | API design | 15 |
| Task 3 + Task 4 (ownership checks) | 20% | Security | 20 |
| Task 4 (background, stoves, timeouts, retries) | 15% | Async and kitchen | 15 |
| All tasks (oral/written explanation) | 15% | Explain it (no AI) | 15 |
| Optional bonus task | +10% | Bonus | +10 |
| **Total** | **100% (+10)** | | **100 (+10)** |

---

## Git Checkpoint Log

| Task | Commit message | Status |
|---|---|---|
| 0 | `docs: add specs, plan and task breakdown` | ✅ `a915640` |
| 1 | `M1: settings, database, middleware, error handler and health` | ✅ `2822a81` (7/7 tests) |
| 2 | `M2-M3: Pydantic schemas and menu endpoints` | ✅ `31/31 tests` |
| 3 | `M4: Argon2 passwords, JWT auth and staff role` | ✅ `41/41 tests` |
| 4 | `M5-M6: orders, weather, payment retries and background kitchen` | ✅ `62/67 tests` (M7 pending) |
| 5 | `M7: SSE live status, sales report and full verification` | ✅ `67/67 tests` |
| 6 | `feat: bonus - staff menu management (POST/PATCH /menu) with 8 tests` | ✅ `5f3c142` (75/75 tests) |
| 7 | `feat: Vercel deployment - entry point, requirements.txt and read-only disk safety` | ✅ `95b1aed` |
| 8 | `feat: redesign the web UI (Highway Signboard) and re-capture demo screenshots` | ✅ (75/75 tests) |

> Remote `origin` = https://github.com/MuhammadHassan-Khan/dhaba-online-starter — every checkpoint above is pushed to `main`. Deployment needs `SECRET_KEY` and `STAFF_PASSWORD` in the Vercel dashboard (see README §8).
