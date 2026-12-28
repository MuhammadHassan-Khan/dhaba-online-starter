# Explain-It Cheat Sheet (15 marks)

The teacher picks a file or function and asks **why** it is written that way. Answer without AI, in your own words. Each entry: the question you may hear → the short answer → where the code is.

---

## 1. The big picture

**Q: What does FastAPI do with my type hints?**
It reads them and does three jobs for me: converts and checks the input (a path `?limit=5` becomes the integer 5, a wrong value becomes a 422), runs the dependencies I asked for, and filters the answer through the return type. I write a normal function; FastAPI is the waiter who checks everything before my code runs.

**Q: Walk me through one request from start to finish.**
1. Uvicorn receives it → 2. FastAPI finds the function by method + path → 3. Pydantic checks the body/query → wrong? **422**, my code never runs → 4. dependencies run (`SessionDep`, `CurrentUser`, `OwnedOrder`) → missing token **401**, wrong role **403**, someone else's order **404** → 5. my function runs the business rules → 6. the return type (`*Public`) removes anything that must not leave → JSON goes out → 7. middleware adds `X-Process-Time` and logs one line. Background work happens **after** the answer is sent.

**Q: Why is the static page mounted last?**
`app.mount("/", StaticFiles(...))` matches *every* path. Mounted first, it would swallow `/menu`, `/orders`… Mounted after the routers, the API answers first and `/` only catches what nothing else matched.

---

## 2. Files you may be asked about

### `config.py` — settings
- **Why `secret_key` with no default?** The app must not start without it: a missing key would mean unsigned or badly signed tokens. `Field(min_length=32)` also refuses a short key. Same idea for `staff_password`.
- **Why `@lru_cache` on `get_settings()`?** `.env` is read once; every request reuses the same object (the test asserts `get_settings() is settings`).
- **Why `extra="ignore"`?** Extra keys in `.env` (comments, keys added later) must not crash the app.

### `database.py` — engine and session
- **Why ONE engine?** A SQLite connection (and its pool) is expensive; one engine per app, one *session* per request.
- **Why `check_same_thread=False`?** FastAPI may use the session from a different thread than the one that created it.
- **Why `yield` in `get_session()`?** It is a generator: everything before `yield` runs before the endpoint, everything after runs afterwards — the session is always closed, even when the endpoint raises. That is also why the test checks `inspect.isgeneratorfunction`.
- **Why seed the menu only if the table is empty?** `create_all()` never adds rows; the seed gives a first menu, and on the second start `select(Dish)).first()` finds rows, so nothing is duplicated.
- **Why make the folder first?** SQLite cannot create `db/`; `mkdir(parents=True)` avoids "unable to open database file".

### `schemas.py` — the public face
- **Why separate models for in/out and never the table?** The return type is a security boundary. `UserPublic` has no `password_hash`, `DishPublic` has no `available`. A new column in the table can never leak, because the schema decides what leaves.
- **Why `from_attributes=True`?** So a schema can read a database row (`OrderPublic.model_validate(order)`) instead of me copying ten fields by hand.
- **Why `mode="before"` on `username` and `address`?** We must clean the raw input *before* the pattern and the length are checked: `"  Sara_1 "` → `"sara_1"`, otherwise a valid name with a space would be rejected.
- **Why a validator that raises `ValueError`?** Pydantic turns `ValueError` into a normal validation error → a 422 with my message ("only once"), not a crash. Never raise other exception types in a validator.
- **Why `exclude_unset` thinking for updates?** In an update model every field defaults to `None`; without care you would overwrite a real value with `None`. Only the fields the client actually sent should change.
- **Why `@computed_field item_count`?** It is derived data (sum of quantities): nobody types it, nobody can send a wrong one, and it appears in `model_dump()` and in the answer automatically.
- **Why `extra="forbid"` on `MenuFilter`?** A typo like `?colr=red` must be a 422, not a filter that silently does nothing while the user believes it worked.

### `security.py` — passwords and tokens
- **Why hash instead of storing the password?** A hash is one-way: mince cannot become meat again. If the database leaks, the passwords are still safe. Argon2 is deliberately slow to make guessing expensive.
- **Why `DUMMY_HASH`?** Argon2 is slow *on purpose*. Without it, a login for an unknown username returns faster than for a real one — an attacker measures the time and discovers valid usernames. This is a **timing attack**. So we always verify something, even for a user who does not exist.
- **Why the same message for wrong name and wrong password?** "No such user" tells an attacker which names exist. One message, one time.
- **Why is the token in the `Authorization: Bearer` header?** It is not in the URL (URLs are logged, in history, in referrers). `OAuth2PasswordBearer` reads it and answers 401 if it is missing — before the body is even checked.
- **Why `sub` and `exp` in the JWT?** `sub` = who you are, `exp` = when it stops working. Signed with `SECRET_KEY` (HS256): anyone can *read* the payload, nobody can *change* it without the key. No secrets go inside — the payload is readable by design.
- **Why `get_current_user` gives 401 and `require_staff` gives 403?** 401 = "I don't know who you are" (no/old/forged token), 403 = "I know who you are, but this door is not yours". Two different questions, two different codes.
- **Why `ensure_staff_account` as a lifespan dependency?** It must run once at start-up, after the tables exist — not on every request, and not twice.

### `routers/` — the endpoints
- **Why 404 instead of 403 for another person's order?** A 403 confirms "order 12 exists" — an attacker can then probe ids. A 404 says nothing. (`get_owned_order` raises `OrderNotFound`.)
- **Why is the price never read from the request?** Anyone can change a request. The price and the dish come from **our** database; the test that sends `"price": 1` for a Rs 1200 Karahi exists exactly for this.
- **Why load all dishes in one query?** `select(Dish).where(col(Dish.id).in_(ids))` is one round-trip instead of ten — and it is safe SQL, values are never pasted into the command (no SQL injection).
- **Why does `POST /orders` return 201?** 201 Created: something new exists now. 200 would also work, but 201 says *what* happened.
- **Why is the cancel a conditional `UPDATE ... WHERE status = "placed"`?** The kitchen may claim the order in the same millisecond. Check-and-change must be one database command, otherwise two people act on the same row. `rowcount != 1` → `CannotCancel` (409): it was not `placed` any more.
- **Why `204` with no body on delete?** "Done, nothing to send" — the client does not need an answer body, only the status.

### `kitchen.py` + `services.py` — the async kitchen
- **Why does `claim_waiting_orders` move orders to `paying` in ONE command?** `UPDATE ... RETURNING` does the check and the change together. Pressing **Start cooking** twice (two people, two clicks) can never pay an order twice.
- **Why `asyncio.Semaphore(stoves)`?** Only `STOVES` (2) dishes may cook at the same time. The semaphore lets exactly two tasks into the critical section; the others wait in line — regardless of how many orders exist.
- **Why catch `PaymentFailed` *inside* `process_order`?** An exception that escapes a task inside `asyncio.TaskGroup` **cancels every other task**. One declined card would cancel everyone's food. Caught inside, only that order becomes `failed` and the rest keep cooking.
- **Why `@retry(times=3)` *and* `asyncio.timeout`?** The payment company is slow and flaky: the timeout bounds one attempt, the retry gives it three tries. Together: at most `3 × PAYMENT_TIMEOUT` seconds, then `PaymentFailed`.
- **Why call `payment_company.charge(...)` through the module?** So the tests can replace exactly that function (`monkeypatch.setattr`) — no internet, no real money, deterministic results.
- **Why `weather_client` with `scope="lifespan"`?** One HTTP client for the whole app, opened at start-up and closed at shutdown — not a new connection per request. It is also the seam the tests override with a fake.
- **Why does a weather problem return 30 minutes instead of raising?** An external outage must never stop ordering: log a `WARNING`, carry on. The app degrades, it does not break.
- **Why `def` for most endpoints and `async def` for kitchen/SSE?** SQLModel and Argon2 are blocking: FastAPI runs `def` in a thread pool so nobody waits. The kitchen and the stream *await* (sleep, network), so they must be `async def`. When unsure: plain `def` is always safe; `async def` with blocking calls inside blocks **every** user.

### `main.py` — glue
- **Why one exception handler for `DhabaError`?** One complaints desk for the whole shop: business code raises `SoldOut()` and knows nothing about HTTP; the handler turns it into `{"detail": ...}` with the right status. Subclasses are caught too, because the handler is registered on the base class.
- **Why middleware?** It wraps **every** request, even 404s and 422s: timing, logging, request ids. It must stay small — it runs for every single request.
- **Why `X-Process-Time`?** You cannot fix what you cannot see; the header (and the log line) show which requests are slow.
- **Why is CORS not needed here?** CORS is a *browser* rule for a frontend on **another** origin. Our page is served from the same address, so it is same-origin — and CORS is never a replacement for login anyway.

### SSE (`/orders/{id}/events`)
- **Why SSE and not WebSockets?** The server talks, the browser listens — a radio, not a phone call. Live order status needs no client messages, so SSE is simpler (and reconnects by itself).
- **Why poll the database instead of pushing from the kitchen?** A fresh `Session` on every poll always reads the latest status, it works with any number of server processes, and there is no in-memory state to lose. Half a second is enough for food.
- **Why does the stream stop?** On `delivered`/`failed`/`cancelled` (nothing more will happen) and after `events_max_seconds` — a stream must not stay open forever.
- **Why does `EventSource` not work here directly?** The browser's `EventSource` cannot send our `Authorization` header, so the page reads the stream with `fetch()` instead.

---

## 3. Security checklist you must be able to defend (6 rules)

| Never | Instead | Why |
|---|---|---|
| Trust a price/total/user id from the request | Read from DB + token | Anyone can change a request |
| Return table objects | Return a `*Public` schema | Hashes and secrets leak |
| Say "no such user" | One message, same time | Attackers learn usernames |
| 403 for someone else's order | 404 | Don't confirm it exists |
| `SECRET_KEY` in code | `.env` + pydantic-settings | Code gets shared |
| `allow_origins=["*"]` | List your frontends | Any site could use your logins |

---

## 4. Rapid-fire: "what does this line do?"

- `Annotated[int, Path(ge=1)]` — a path value, an integer, at least 1; anything else is a 422.
- `Depends(get_session)` / `SessionDep` — FastAPI runs that function first and passes its result in.
- `session.refresh(dish)` — reload the row; now the database-generated `id` is filled in.
- `session.commit()` — actually write the transaction; without it nothing is saved.
- `response.headers["X-Process-Time"]` — add a header to the answer before it leaves.
- `Counter(...)` — counts occurrences; `most_common(1)` gives the best seller.
- `async with asyncio.TaskGroup()` — run all orders together; if one *raises*, the others are cancelled (which is why we catch inside).
- `lru_cache` — compute once, reuse the same object afterwards.

---

## 5. How to answer (method)

1. **Say what it is for** in one sentence ("this protects…", "this saves…").
2. **Say what would happen without it** — that is the "why".
3. **Name the code**: point at the line or the test that proves it.
4. Keep it under 30 seconds. If you do not know, say which part you would check (the docs link in the TODO comment) — do not guess.
