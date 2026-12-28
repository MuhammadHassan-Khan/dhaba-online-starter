# Implementation Plan — Dhaba Express Online

> How we implement `specs.md`: architecture, design decisions, file-by-file responsibilities, and the step-by-step build order. Task weights and commit checkpoints are in `task.md`.

---

## 1. Architecture

FastAPI glues together Uvicorn (server), Starlette (routing/middleware/SSE), Pydantic (validation/serialization) and SQLModel (SQLite). The app is deliberately layered so that business rules are easy to test and secrets never cross a boundary.

```
                    Browser (app/static: index.html, app.js)
                  fetch() + Authorization: Bearer <JWT>  |  SSE stream
                                     │
                                     ▼
 ┌───────────────────────────────────────────────────────────────────────┐
 │  app/main.py  — FastAPI(title=..., dependencies=[lifespan startup])   │
 │    middleware (X-Process-Time + log)  →  @exception_handler(DhabaError)│
 │    include_router: menu | auth | orders | kitchen | reports            │
 │    app.mount("/", StaticFiles("app/static"))  ← LAST                   │
 └───────────────────────────────────────────────────────────────────────┘
          │                        │                         │
          ▼                        ▼                         ▼
   ┌─────────────┐         ┌────────────────┐        ┌────────────────┐
   │  routers/   │────────▶│  dependencies  │        │  schemas.py    │
   │ menu,auth,  │  uses   │ SessionDep,    │        │ Pydantic in/out│
   │ orders,     │         │ SettingsDep,   │        │ (public face)  │
   │ kitchen,    │         │ CurrentUser,   │        └────────────────┘
   │ reports     │         │ StaffUser,     │
   └──────┬──────┘         │ OwnedOrder,    │
          │                │ WeatherClient  │
          │                └───────┬────────┘
          ▼                        ▼
   ┌────────────────────────────────────────────┐   ┌────────────────────┐
   │  services: security.py, kitchen.py,        │──▶│  SQLite (models.py)│
   │  services.py, payment_company.py, retry.py │   │ User, Dish, Order, │
   └────────────────────────────────────────────┘   │ OrderItem          │
                          │                          └────────────────────┘
                          ▼
        External: Open-Meteo (rain)  ·  Pretend payment company
```

### Request journey (come back to this when debugging)
1. **Arrives** at Uvicorn → HTTP middleware starts the timer.
2. **Route matched** by method + path (fixed paths before `{param}` patterns; static mount is last).
3. **Input checked** by FastAPI/Pydantic → bad data stops here with `422`, endpoint never runs.
4. **Dependencies resolved in chain** (`SettingsDep`, `SessionDep`, `oauth2_scheme → get_current_user → require_staff`, `OwnedOrder`, `WeatherClient`) → missing/bad token stops with `401`, wrong role `403`, other user's order `404`.
5. **Endpoint runs** our business rules, reading all prices/ids from the DB.
6. **Response filtered** by the return type (`*Public` schemas) → JSON leaves; middleware adds `X-Process-Time`.
7. **Background task** (if any) runs *after* the response is sent.

---

## 2. File-by-File Responsibilities

| File | Ready / Ours | Responsibility |
|---|---|---|
| `models.py` | READY | 4 SQLModel tables + `MENU` seed rows |
| `errors.py` | READY | `DhabaError` hierarchy with status codes and messages |
| `logs.py` | READY | Console + `logs/dhaba.log` logging setup |
| `retry.py` | READY | `@retry(times, on)` async decorator for payment |
| `payment_company.py` | READY | Fake `charge()` — random delay + `PAYMENT_FAIL_RATE` |
| `app/static/*` | READY | Web page calling our API |
| `tests/*` | READY (do not edit) | 67 tests, isolated temp DB + fake weather |
| `config.py` | Ours (M1) | `Settings` from `.env`, `Field` constraints, `@lru_cache get_settings()`, `SettingsDep` |
| `database.py` | Ours (M1) | One `engine`, `init_db()` (lifespan), `get_session()` (`yield`), `SessionDep` |
| `main.py` | Ours (M1) | `FastAPI(...)` lifespan deps, middleware, exception handler, `/health`, routers, static mount |
| `schemas.py` | Ours (M2) | All input/output Pydantic models, validators, computed `item_count` |
| `routers/menu.py` | Ours (M3) | `GET /menu`, `GET /menu/{dish_id}` |
| `security.py` | Ours (M4) | Argon2 hash/verify, `authenticate` with `DUMMY_HASH`, JWT encode/decode, `CurrentUser`, `StaffUser`, `ensure_staff_account` |
| `routers/auth.py` | Ours (M4) | `/auth/register`, `/auth/token`, `/auth/me` |
| `routers/orders.py` | Ours (M5, M7) | `get_owned_order`/`OwnedOrder`, order CRUD + cancel, SSE `/events` |
| `services.py` | Ours (M6) | `weather_client` (lifespan), `delivery_minutes()`, `take_payment()` with `@retry` + `asyncio.timeout` |
| `kitchen.py` | Ours (M6) | `process_order()` and `process_all()`; 3 helpers are READY |
| `routers/kitchen.py` | Ours (M6) | `POST /kitchen/cook` (202 + `BackgroundTasks`) |
| `routers/reports.py` | Ours (M7) | `GET /reports/sales` |

---

## 3. Key Design Decisions

| Decision | Why |
|---|---|
| Separate `models.py` (tables) and `schemas.py` (public Pydantic) | A return type is a security boundary: adding a column to a table can never accidentally leak a hash, `available` flag or secret. All read-from-row schemas set `from_attributes=True`. |
| `extra="forbid"` on `MenuFilter` | A typo like `?colr=red` must give `422`, not silently do nothing. |
| `get_owned_order` returns `404` for other users' orders | A `403` confirms that order #12 exists; `404` reveals nothing to an attacker. |
| `claim_waiting_orders()` = one `UPDATE ... WHERE status='placed' ... RETURNING` | Database does check-and-change atomically. Double-clicking "Start cooking" or racing with cancel can never double-charge. |
| Conditional `UPDATE ... WHERE status='placed'` on cancel | Same race protection; `rowcount != 1` → `CannotCancel` (`409`). |
| `PaymentFailed` caught *inside* `process_order` | An exception escaping into `asyncio.TaskGroup` cancels all sibling orders; isolation keeps them running. |
| `asyncio.Semaphore(STOVES)` around `cook_dish` | Enforces the stove limit regardless of how many orders arrive. |
| `@retry(times=3, on=PaymentFailed)` + `asyncio.timeout` | Slow or flaky payment fails cleanly within `PAYMENT_TIMEOUT`, up to 3 tries. |
| SSE via polling `current_status()` with a **new session each poll** | Simple, works with any number of server processes, no in-memory pub/sub. `StatusEvent` only emitted on change; stops at `FINAL_STATUSES` or `EVENTS_MAX_SECONDS`. |
| Weather failure returns 30 minutes | External outage must not break ordering; log a `WARNING` and carry on. |
| `lifespan` dependencies for `init_db`, `ensure_staff_account`, `weather_client` | Set up once at start-up, cleaned up on shutdown; `@app.on_event` is legacy. |
| `def` for blocking DB/Argon2 endpoints, `async def` for kitchen/SSE | FastAPI runs `def` in a thread pool so SQLModel and pwdlib never block the event loop. |
| `test_*.py` use `TestClient(app)` as context manager + `dependency_overrides` | Runs lifespan start-up, uses temporary SQLite, fake weather and non-failing payment — no internet, no real money. |

---

## 4. Implementation Approach (Milestone by Milestone)

Each milestone is completed **in order**, verified with its test file (`-x` stops at the first failure), then committed and pushed.

### Milestone 1 — Foundation: settings, DB, start-up
- `config.py`: add every field from `.env.example` with `Field` constraints (`secret_key` and `staff_password` required, `secret_key min_length=32`, `staff_password min_length=8`, `stoves` 1–10, `token_minutes` 1–1440, etc.).
- `database.py`: `init_db()` creates `db/` folder for SQLite, calls `SQLModel.metadata.create_all(engine)`, seeds `MENU` only when `Dish` table is empty, logs one INFO line; `get_session()` yields `Session(engine)` inside `with`.
- `main.py`: `@app.middleware("http")` timing + log; `@app.exception_handler(DhabaError)` → `JSONResponse`; `GET /health` using `SettingsDep` with `tags=["health"]`.
- **Verify:** `uv run fastapi dev` → `/docs`, `/health`; `uv run pytest tests/test_1_setup.py -x`.

### Milestone 2 — Public schemas (Pydantic)
- Fill all classes in `schemas.py`: field constraints, `"before"` validators that strip/lowercase, `no_repeated_dishes` raising `ValueError` with `"only once"`, `extra="forbid"` on `MenuFilter`, `@computed_field item_count`, `from_attributes=True` on all output models.
- **Verify:** `uv run pytest tests/test_2_schemas.py -x` (no app or DB needed; can be done in parallel with M1).

### Milestone 3 — Menu endpoints
- `routers/menu.py`: build `select(Dish).where(Dish.available == True)`, append `.where()` per provided filter (`max_price`, `spicy`, `col(Dish.name).icontains(search)`), `order_by(Dish.name)`, return `list[DishPublic]`.
- `GET /menu/{dish_id}` with `Path(ge=1)`, `404` if missing/unavailable.
- **Verify:** `uv run pytest tests/test_3_menu.py -x`.

### Milestone 4 — Accounts & security
- `security.py`: `hash_password`/`verify_password` (Argon2), `authenticate` (strip+lower username; `DUMMY_HASH` on miss for constant timing), `create_access_token` (`sub`, `exp`), `get_current_user` (one reusable 401), `require_staff` (403), `ensure_staff_account` (lifespan).
- `routers/auth.py`: `/auth/register` (201, `UsernameTaken` → 409), `/auth/token` (`OAuth2PasswordRequestForm`, 401 on failure), `/auth/me`.
- **Verify:** `uv run pytest tests/test_4_auth.py -x` (includes SQL-injection username and expired-token tests).

### Milestone 5 — Orders
- `routers/orders.py`: `get_owned_order` → `OwnedOrder`; `POST /orders` loads all dishes in one `in_()` query, builds `Order` + `OrderItem` with DB prices, `BadOrder` for unknown or sold-out dishes; `GET /orders` with `status`, `limit`, `offset`, newest first; `GET /orders/{id}`; `POST /orders/{id}/cancel` with conditional update → `CannotCancel` (`409`).
- **Verify:** `uv run pytest tests/test_5_orders.py -x` (includes forged `"price": 1` attack).

### Milestone 6 — Weather, payment & kitchen
- `services.py`: `weather_client` lifespan `httpx2.AsyncClient(timeout=5)`; `delivery_minutes()` (rain → 50, else 30, any error → 30 + WARNING); `take_payment()` with `@retry(times=3, on=PaymentFailed)` and `asyncio.timeout` calling `payment_company.charge` via the module.
- `kitchen.py`: `process_order()` (catch `PaymentFailed` → `failed`, then `paid` → semaphore `cooking` → `cook_dish` → `delivered`); `process_all()` (one `delivery_minutes` call, `Semaphore(STOVES)`, `TaskGroup`, completion log).
- `routers/kitchen.py`: `POST /cook` (202, `StaffUser`, `WeatherClient`, `BackgroundTasks`, `CookStarted`).
- **Verify:** `uv run pytest tests/test_6_kitchen.py -x` (including the "never more than 2 stoves" test).

### Milestone 7 — Live status & report
- `routers/orders.py`: `GET /orders/{id}/events` — `EventSourceResponse`, loop until `events_max_seconds`, yield `ServerSentEvent(data=StatusEvent, event="status")` only when changed, stop on `FINAL_STATUSES`, `await asyncio.sleep(poll_seconds)`.
- `routers/reports.py`: `GET /reports/sales` — `orders`, sorted `by_status`, `revenue` from delivered only, `best_seller` via `Counter` of delivered item quantities.
- **Verify:** `uv run pytest` → **all 67 green**, then run the full browser flow.

---

## 5. End-to-End Data Flow (one order)

1. Customer calls `POST /orders` with JWT + `OrderCreate` → `CurrentUser` validates token → `OrderCreate` validates items → one DB query loads dishes → `Order` + `OrderItem` saved with `status="placed"` and DB prices → `201 OrderPublic`. Browser opens `GET /orders/{id}/events` and displays updates.
2. Staff calls `POST /kitchen/cook` → `StaffUser` passes → `claim_waiting_orders()` atomically sets `paying` → `202 {"waiting": N}` returns immediately and `process_all` is queued as a background task.
3. `process_all` fetches rain once, creates `Semaphore(STOVES)` and a `TaskGroup`; each `process_order` calls `take_payment` (up to 3 tries, 2 s timeout). Failure → `failed` for that order only. Success → `paid` → acquire stove → `cooking` → `await cook_dish` → `delivered` with `delivery_minutes`.
4. The SSE loop reads the fresh status from the DB every `POLL_SECONDS`, emits each distinct `StatusEvent`, and closes on a final status.
5. Staff calls `GET /reports/sales` → counts all orders, groups by status, sums revenue of `delivered` orders, finds `best_seller`.

---

## 6. Verification & Git Workflow

- **Per task:** implement → `uv run pytest tests/test_<n>_*.py -x` → check `/docs` when endpoints are added → commit with a clear message (`M1: settings, database and start-up`) → push to GitHub.
- **Final:** `uv run pytest` (67/67), end-to-end browser demo, verify `.env`, `db/`, `logs/` are not tracked.
- **Git hygiene:** work in `dhaba-online-starter/` (the repo root), never commit `.env` or test edits, one commit per task so progress is traceable.
