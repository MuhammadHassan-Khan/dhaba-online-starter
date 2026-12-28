# Dhaba Express Online

Dhaba Express goes online. You turn the restaurant from the Python course into a real **FastAPI** app:

- customers register, log in, see the menu, order several dishes, and cancel
- staff start the kitchen: payment, two stoves, delivery time from the live weather
- customers watch their order change **live** on a web page
- staff see a sales report

The web page is **ready** (`app/static`). You build the API behind it. **67 ready tests** tell you when each part works.

## 1. Set up (15 minutes)

```bash
uv sync                      # installs FastAPI, SQLModel, PyJWT, pwdlib and pytest
cp .env.example .env         # Windows: copy .env.example .env
uv run python -c "import secrets; print(secrets.token_hex(32))"
```

Paste the long text from the last command into `.env` as `SECRET_KEY`. Change `STAFF_PASSWORD` too.

Run the app (after Milestone 1 it starts):

```bash
uv run fastapi dev
```

> **Windows note (this machine):** an Application Control policy blocks the `pytest`, `fastapi` and `uvicorn` exe shims from the uv cache. Use these equivalents instead:
>
> ```bash
> uv run python -m pytest          # instead of: uv run pytest
> uv run python -m fastapi dev     # instead of: uv run fastapi dev
> uv run python -m uvicorn app.main:app --port 8000   # plain server
> ```

- API docs: http://127.0.0.1:8000/docs
- Web page: http://127.0.0.1:8000

## 2. The files

| File | Ready or yours | Milestone |
|---|---|---|
| `models.py`, `errors.py`, `logs.py`, `retry.py`, `payment_company.py`, `static/` | Ready: read them first | |
| `config.py`, `database.py`, `main.py` | Yours | 1 |
| `schemas.py` | Yours | 2 |
| `routers/menu.py` | Yours | 3 |
| `security.py`, `routers/auth.py` | Yours | 4 |
| `routers/orders.py` | Yours | 5 and 7 |
| `services.py`, `kitchen.py`, `routers/kitchen.py` | Yours (kitchen.py has 3 ready helpers) | 6 |
| `routers/reports.py` | Yours | 7 |
| `tests/` | Ready: do not change them | |

Every file you write has **TODO** comments that say what to do, with a link to the docs.

## 3. Seven milestones

Do them in order. A milestone is done when its tests pass.

| # | What you build | Test |
|---|---|---|
| 1 | Settings, database, start-up, middleware, error handler, `/health` | `uv run pytest tests/test_1_setup.py -x` |
| 2 | Pydantic schemas: what comes in, what goes out | `uv run pytest tests/test_2_schemas.py -x` |
| 3 | `GET /menu` with filters, `GET /menu/{dish_id}` | `uv run pytest tests/test_3_menu.py -x` |
| 4 | Register, log in (JWT), `/auth/me`, staff only | `uv run pytest tests/test_4_auth.py -x` |
| 5 | Place, list, read and cancel orders | `uv run pytest tests/test_5_orders.py -x` |
| 6 | Weather, payment, kitchen in the background | `uv run pytest tests/test_6_kitchen.py -x` |
| 7 | Live status (SSE), sales report | `uv run pytest tests/test_7_live.py -x` |

Everything: `uv run pytest`

Tests of later milestones fail until you write those parts. That is normal.

## 4. Try it like a user

1. Open http://127.0.0.1:8000, register a customer, order something
2. In a private window, log in as the staff account from `.env` and press **Start cooking**
3. Watch the customer's order change: paying, paid, cooking, delivered
4. The payment company fails sometimes, on purpose. Some orders end as **failed**

### Screenshots of one full run (`docs/screenshots/`)

| Step | Screenshot |
|---|---|
| Log in or register | `01-login.png` |
| The menu and the cart (2 x Chai + Karahi = Rs 1360) | `02-menu-and-cart.png` |
| Customer places the order → `placed` | `03-order-placed.png` |
| Two orders waiting | `04-two-orders-placed.png` |
| Staff view: kitchen + sales report (revenue Rs 0) | `05-staff-kitchen-report-empty.png` |
| **Start cooking** → `202 Accepted`, "3 orders went to the kitchen" | `06-start-cooking-202.png` |
| Sales report after cooking: Rs 1870, best seller Chai, 3 delivered | `07-sales-report-delivered.png` |
| Customer sees both orders **delivered** via the live stream | `08-customer-orders-delivered-live.png` |

## 5. Rules

- `.env`, `db/` and `logs/` never go on GitHub (`.gitignore` is ready)
- Only made-up data: no real names, phone numbers or addresses
- Use AI to learn, but you must explain every line of your code without it
- Do not change the tests

## 6. Hand in

- Your GitHub link with a README that says how to run it
- A short video or screenshots: a customer orders, staff cook, the order is delivered (see `docs/screenshots/`)
- Your answer sheet, when your lead gives it to you

## 7. Preparing to explain your code (15 marks)

`docs/explain-it.md` is a cheat sheet of likely questions per file — *why 404 and not 403*, *why the price comes from the database*, *why the semaphore*, and so on. Read it, then explain it in your own words.

## 8. Deploying to Vercel (bonus)

The project is set up for Vercel's Python runtime:

- `main.py` (root) is the entry point Vercel imports — it re-exports the same `app` as `uv run fastapi dev`
- `vercel.json` sends every path to that entry point
- `requirements.txt` is what pip installs there (same versions as `uv.lock`)
- When `VERCEL=1` is set, SQLite moves to `/tmp` and the log file is skipped — the project folder on Vercel is read-only

**Two environment variables must be set in the Vercel dashboard** (Project → Settings → Environment Variables). They are never committed, exactly like `.env` locally:

| Name | Value |
|---|---|
| `SECRET_KEY` | a long random string, 32+ characters |
| `STAFF_PASSWORD` | the staff login password, 8+ characters (the account name stays `owner`) |

Optional, to stay inside Vercel's time limits: `COOK_SECONDS=1`, `EVENTS_MAX_SECONDS=8`.

Then push to `main` (or press *Redeploy*). Note the database lives in `/tmp`: it resets when Vercel restarts the function — a demo server, not a production one.
