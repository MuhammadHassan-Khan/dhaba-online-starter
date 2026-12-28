# Specifications — Dhaba Express Online

> The complete specification of what we are building. Implementation details live in `plan.md`; the task-by-task breakdown with weights lives in `task.md`.

---

## 1. Project Overview

**Dhaba Express Online** is the web API version of the Dhaba Express restaurant built in the Python course. It turns a single-user, in-process restaurant simulation into a **multi-user, secure, concurrent FastAPI application** with a ready web front end.

- Customers register, log in, browse the menu, place orders for several dishes, view their own orders, cancel an order, and watch its status change **live**.
- Staff log in with a dedicated staff account, start the kitchen with one button, and read a sales report.
- The kitchen processes every claimed order **in the background**: payment (pretend company, may be slow or fail), two stoves, and delivery time calculated from live weather in Karachi.

The HTML/CSS/JavaScript web page (`app/static/`) and 67 pytest tests (`tests/`) are **already provided**. We build the API behind them.

### Tech Stack (pinned in `pyproject.toml` / `uv.lock`)

| Component | Technology |
|---|---|
| Web framework | FastAPI `>=0.169.1` (`fastapi[standard]`, includes Uvicorn, Starlette, SSE, httpx2) |
| Validation | Pydantic 2 (via FastAPI) |
| Database | SQLModel `>=0.0.53` on SQLite (`db/dhaba.db`) |
| Passwords | `pwdlib[argon2] >=0.4.2` (Argon2id) |
| Tokens | PyJWT `>=2.15.1` (HS256) |
| Settings | `pydantic-settings` reading `.env` |
| Tests | pytest `>=9.2.0` + `TestClient` |
| Python | `>=3.12` |

---

## 2. Problem Statement

The original Dhaba Express ran locally for one person: statuses were fixed steps and no two people used it at the same time. Putting it online creates real problems that this project must solve:

1. **Multiple users at once** — customers and staff act concurrently. Two requests can touch the same order at the same moment (e.g. cancel vs. kitchen claim, or pressing "Start cooking" twice).
2. **Trust boundaries** — anything sent by a client (prices, totals, user IDs, roles) can be forged. The server must own all prices and all authorisation decisions.
3. **Secrets and privacy** — passwords must never be stored in plain text; hashes, `.env` secrets and other people's orders must never leak through responses or error messages.
4. **Slow external work** — payment and weather are slow or unreliable; the customer's request must not block while food is being cooked, and one failed payment must not break other orders.
5. **Limited resources** — only `STOVES` (default 2) dishes can cook at the same time, no matter how many orders arrive.
6. **Live feedback** — the browser must see each status change without reloading or hammering the server.

### Goals

**Functional goals**
- G1: A working public menu with filtering and single-dish lookup.
- G2: Customer registration, login, and identity lookup using signed tokens; staff role separation.
- G3: Placing, listing, reading and safely cancelling orders, with prices always taken from the database.
- G4: A background kitchen that claims waiting orders atomically, pays with retries, cooks with a stove limit, and computes delivery time from live weather.
- G5: Live order status stream (Server-Sent Events) and a staff-only sales report.
- G6: A ready web page that drives the whole flow from register to delivered.

**Non-functional / quality goals**
- G7: Strict input/output schemas; no database table object is ever returned directly.
- G8: Consistent, secure error handling (401/403/404/409/422) and clear JSON error messages.
- G9: Testable design — 67 provided tests pass without internet or real money (fake weather, fake payment, isolated test DB).
- G10: Observable app — structured logging, request timing middleware, and `/docs` self-documentation.
- G11: Explainability — every line of our code can be explained without AI.

---

## 3. Scope

**In scope:** the 12 TODO files of `dhaba-online-starter`, the `.env` configuration, running the app locally, passing all 67 tests, and a full end-to-end order demo.

**Out of scope:** real payments (payment company is a pretend module), real user data (made-up data only), editing provided tests or "READY" files, CORS / separate frontend, deployment (optional bonus), and real account lockout (optional bonus).

---

## 4. Users, Roles & Permissions

| Role | How created | What they may do |
|---|---|---|
| Anonymous | — | `GET /health`, `GET /menu`, `GET /menu/{id}`, `POST /auth/register`, `POST /auth/token`, static web page |
| Customer | `POST /auth/register` | Everything anonymous + `POST /orders`, `GET /orders`, `GET /orders/{id}` (own only), `POST /orders/{id}/cancel` (own only), `GET /orders/{id}/events` (own only) |
| Staff | Created once at start-up from `.env` (`STAFF_USERNAME` / `STAFF_PASSWORD`) | Everything customer + read/cancel/stream **any** order, `POST /kitchen/cook`, `GET /reports/sales` |

**Authorisation rules**
- No token / invalid or expired token → `401 Unauthorized` with `WWW-Authenticate: Bearer` (checked *before* body validation).
- Customer accessing a staff endpoint → `403 Forbidden` (`"Staff only"`).
- Customer accessing **another person's** order → `404 Not Found` (never 403, so the existence of the order is not revealed).

---

## 5. Data Model (READY — `app/models.py`)

Four SQLModel tables:

| Table | Fields | Notes |
|---|---|---|
| `User` | `id`, `username` (unique, indexed), `password_hash`, `role` (`customer`/`staff`), `created_at` | Password hash only; never returned |
| `Dish` | `id`, `name` (unique), `price` (rupees), `spicy`, `available` | 8 seeded dishes; `Nihari` starts `available=False` (sold out) |
| `Order` | `id`, `user_id` (FK), `status`, `total`, `address`, `note`, `delivery_minutes`, `created_at`, `items` (relationship) | `status` indexed |
| `OrderItem` | `id`, `order_id` (FK), `dish_id` (FK), `dish_name`, `quantity`, `unit_price`, `line_total` | `unit_price` snapshots the price on the day of the order |

### Order State Machine

```
placed ──(kitchen claim)──> paying ──(payment ok)──> paid ──(free stove)──> cooking ──> delivered
  │                           │
  │                           └──(3 failed payment tries)──> failed
  └──(customer cancel)──> cancelled
```

- `FINAL_STATUSES = ("delivered", "failed", "cancelled")` — stream ends and no further change happens.
- **Why `paying` exists:** `claim_waiting_orders()` moves every `placed` order to `paying` in **one atomic SQL `UPDATE ... RETURNING`**, so pressing "Start cooking" twice never pays an order twice.
- Cancellation uses a conditional `UPDATE ... WHERE id = :id AND status = 'placed'`; if `rowcount != 1`, raise `CannotCancel` (`409`).
- `failed` is isolated to that single order; other orders in the `TaskGroup` continue.

---

## 6. Features & API Contract

### 6.1 Health & Documentation

| Method / Path | Auth | Success | Description |
|---|---|---|---|
| `GET /health` | Anyone | `200 {"status":"ok","app":<app_name>}` | Liveness check |
| `GET /docs`, `/redoc`, `/openapi.json` | Anyone | `200` | Auto-generated API docs |

### 6.2 Menu (Milestone 3)

| Method / Path | Auth | Success | Errors |
|---|---|---|---|
| `GET /menu` | Anyone | `200 list[DishPublic]` | `422` for unknown query params (`extra="forbid"`) |
| `GET /menu/{dish_id}` | Anyone | `200 DishPublic` | `422` if `< 1`, `404` if missing or unavailable |

Query filters (`MenuFilter`, all optional): `max_price >= 1`, `spicy: bool`, `search` (max 30 chars, case-insensitive substring of name). Only `available == True` dishes are returned, sorted by name. `DishPublic` exposes only `id, name, price, spicy` — `available` is hidden.

### 6.3 Accounts & Login (Milestone 4)

| Method / Path | Auth | Success | Errors |
|---|---|---|---|
| `POST /auth/register` | Anyone | `201 UserPublic` | `422` bad username/password, `409 UsernameTaken` |
| `POST /auth/token` | Anyone (form data) | `200 Token` | `401` `"Incorrect username or password"` |
| `GET /auth/me` | `CurrentUser` | `200 UserPublic` | `401` |

- `UserCreate`: username 3–20 chars, `^[a-z0-9_]+$`, `"before"` validator strips spaces and lowercases; password 8–64 chars.
- `UserPublic`: `id, username, role` only — never `password_hash`.
- `Token`: `access_token`, `token_type="bearer"`. JWT contains `sub` (username) and `exp` (now + `TOKEN_MINUTES`), signed with `SECRET_KEY` (`HS256`), at least 32 chars from `.env`. No secrets in the payload.
- Argon2 hashing via `pwdlib`; `authenticate()` verifies against `DUMMY_HASH` for unknown users to prevent timing attacks, and returns the same error message for wrong username and wrong password.
- `ensure_staff_account()` creates the staff user once at start-up if absent.

### 6.4 Orders (Milestone 5)

| Method / Path | Auth | Success | Errors |
|---|---|---|---|
| `POST /orders` | `CurrentUser` | `201 OrderPublic` | `422` schema rules, `400 BadOrder` (unknown/sold-out dish) |
| `GET /orders` | `CurrentUser` | `200 list[OrderPublic]` (own orders, newest first) | `422` invalid filter |
| `GET /orders/{order_id}` | `OwnedOrder` | `200 OrderPublic` | `404 OrderNotFound` |
| `POST /orders/{order_id}/cancel` | `OwnedOrder` | `200 OrderPublic` | `404 OrderNotFound`, `409 CannotCancel` |

- `OrderItemIn`: `dish_id >= 1`, `quantity` 1–20 (default 1).
- `OrderCreate`: 1–10 items, no repeated `dish_id` (validator message contains `"only once"`), `address` 10–200 chars with a `"before"` strip validator, optional `note` max 200 chars.
- **All dishes are loaded in ONE query** (`col(Dish.id).in_(ids)`); price, name and `line_total` come from the database dish, never from the request. `order.total` is the sum of `line_total`.
- `GET /orders` filters: `status: OrderStatus | None`, `limit` 1–50 (default 20), `offset >= 0` (default 0).
- `OrderPublic` includes `id, status, total, address, note, delivery_minutes, created_at, items` and a computed `item_count` (sum of quantities).
- `get_owned_order` dependency: returns the order only if `order.user_id == user.id` or `user.role == "staff"`, otherwise raises `OrderNotFound` (404).

### 6.5 Kitchen (Milestone 6)

| Method / Path | Auth | Success | Description |
|---|---|---|---|
| `POST /kitchen/cook` | `StaffUser` | `202 CookStarted {"waiting": N}` | Claims all `placed` orders atomically and schedules `process_all` as a background task; responds before cooking starts |

- One shared `httpx2.AsyncClient` as a `lifespan` dependency (`WeatherClient`).
- `delivery_minutes(client)`: calls Open-Meteo (`CITY_LAT`, `CITY_LON`, `current="rain"`); `50` if `rain > 0`, else `30`; on any HTTP/key/type/value error log a `WARNING` and return `30` (app carries on offline).
- `take_payment(order_id, amount)`: wrapped with `@retry(times=3, on=PaymentFailed)` and `asyncio.timeout(PAYMENT_TIMEOUT)`; `TimeoutError`/`ConnectionError` → `PaymentFailed`. Calls `payment_company.charge` through the module so tests can replace it.
- `process_order()`: `paying → paid → (acquire stove semaphore) → cooking → (COOK_SECONDS) → delivered` with `delivery_minutes`. `PaymentFailed` is caught **inside** `process_order` → `set_status(..., "failed")` and return, so the `TaskGroup` never cancels sibling orders.
- `process_all()`: computes `minutes` once, creates `asyncio.Semaphore(STOVES)` and one `TaskGroup` task per claimed order, logs completion.

### 6.6 Live Status & Sales Report (Milestone 7)

| Method / Path | Auth | Success | Description |
|---|---|---|---|
| `GET /orders/{order_id}/events` | `OwnedOrder` | `200` SSE stream (`event: status`) | Polls `current_status()` (fresh session each time) every `POLL_SECONDS`, emits `StatusEvent` only on change, ends on `FINAL_STATUSES` or `EVENTS_MAX_SECONDS` |
| `GET /reports/sales` | `StaffUser` | `200 SalesReport` | `orders` (total count), `by_status` (sorted counts), `revenue` (sum of `total` for **delivered** only), `best_seller` (dish name with highest quantity in delivered orders, or `None`) |

- `StatusEvent`: `order_id`, `status: OrderStatus`, `delivery_minutes: int | None = None`.
- Polling with a fresh DB session works across any number of server processes and avoids in-memory pub/sub.

### 6.7 Provided Web Page (READY — `app/static/`)

`index.html`, `style.css`, `app.js` — single page served from `/` (mounted **last**, after all routers). It calls our API with `fetch()` and `Authorization: Bearer <token>`, registers/logs in customers and staff, places orders, starts cooking, streams live status, and displays the sales report. Same origin, so no CORS is needed.

---

## 7. Cross-Cutting Requirements

### Input / Output Discipline
- Separate Pydantic schemas (`schemas.py`) for everything that comes in and goes out, with `ConfigDict(from_attributes=True)` where reading table rows.
- All public schemas use `extra="forbid"` for filters so typos produce `422` instead of silent ignore.
- Never return a table model directly; never expose `password_hash`, `available`, or internal fields.

### Error Handling (`errors.py` + one handler in `main.py`)
| Error class | Status | Message |
|---|---|---|
| `BadOrder` | 400 | `"This order is not possible"` |
| `PaymentFailed` | 402 | `"Payment failed"` |
| `OrderNotFound` | 404 | `"Order not found"` |
| `UsernameTaken` | 409 | `"Username already taken"` |
| `CannotCancel` | 409 | `"Only placed orders can be cancelled"` |

All `DhabaError` subclasses become `JSONResponse(status_code=exc.status_code, content={"detail": exc.message})` through one `@app.exception_handler(DhabaError)`. Validation errors return FastAPI's standard `422` with `detail` list.

### Observability
- `@app.middleware("http")` adds `X-Process-Time` (milliseconds) to every response and logs `method path -> status (ms)`.
- `logs.py` writes INFO/WARNING lines to console and `logs/dhaba.log`.

### Security Checklist
- Never trust a price, total or user ID from the request — read from DB and JWT.
- Never return table objects; return public schemas.
- Same login error message and timing for unknown user and wrong password.
- Return `404` for another user's order, not `403`.
- Keep `SECRET_KEY` in `.env`, never in code or GitHub; require ≥ 32 chars.
- No wildcard CORS (`allow_origins=["*"]`); no CORS needed since we serve our own page.

### Configuration (`.env`, from `.env.example`)
`APP_NAME`, `DATABASE_URL`, `SECRET_KEY`, `TOKEN_MINUTES`, `STAFF_USERNAME`, `STAFF_PASSWORD`, `STOVES`, `COOK_SECONDS`, `PAYMENT_TIMEOUT`, `PAYMENT_FAIL_RATE`, `PAYMENT_MAX_DELAY`, `CITY_LAT`, `CITY_LON` (+ code defaults for `algorithm`, `weather_url`, `poll_seconds`, `events_max_seconds`). `.env`, `db/` and `logs/` are gitignored.

---

## 8. Acceptance Criteria & Deliverables

**Definition of done**
1. `uv sync`, `copy .env.example .env`, set a 64-char `SECRET_KEY` and a real `STAFF_PASSWORD`.
2. `uv run fastapi dev` starts cleanly; `/docs` lists exactly the 13 endpoints above, grouped by tag, with an Authorize button.
3. `uv run pytest` passes **all 67 tests** (run milestone by milestone with `-x`).
4. End-to-end browser demo: register → order → staff presses Start cooking → status moves `paying, paid, cooking, delivered` (or `failed`) → staff sales report shows the revenue.
5. All code explained without AI; tests and READY files untouched; `.env` not in GitHub.

**Hand-in:** GitHub repository link + README with run instructions + short video or screenshots of one complete order + answer sheet (if given by lead).

**Marking (100 + 10 bonus):** Works 35 · API design 15 · Security 20 · Async/kitchen 15 · Explain it 15 · Bonus +10 (e.g. staff dish CRUD, dish photos, account lockout, WebSocket chat, MCP menu tool, Docker/Vercel + Postgres, refresh tokens — each with its own test).
