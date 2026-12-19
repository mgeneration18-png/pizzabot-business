# PizzaBot API (development stage)

The HTTP API is a separate development process. It does not change the bot's polling flow or database schema. Install dependencies in the project virtual environment, start the bot once so its tables and initial menu exist, then run:

```powershell
python api_main.py
```

The API binds to `127.0.0.1:8000` for local development. Do not expose it publicly without production HTTPS, rate limiting, deployment configuration, and security review.

Cross-origin requests are accepted only from the HTTPS origin parsed from `MINI_APP_URL`. Keep this setting restricted to the deployed Mini App origin; local development may use a same-origin proxy. Tenant-aware requests send `X-Tenant-Slug`; the slug selects a bot binding, and protected requests are verified with that tenant bot's token. A slug is a selector, not proof of identity. Do not send bot tokens to the Mini App.

The Mini App accepts `?tenant=<slug>` and sends the corresponding `X-Tenant-Slug` header. In a migrated database, each active tenant must have a bot binding whose `token_secret_ref` points to an environment variable, for example `env:PIZZABOT_BOT_TOKEN_CAFE_A`; raw tokens must never be stored in the database. The current test tenant uses `env:BOT_TOKEN`. Until bot runtime/webhook onboarding is complete, this mapping only routes API requests; it does not start a second Telegram polling worker.

## Endpoints

- `GET /api/v1/menu` — public active catalog from the database.
- `GET /api/v1/media/{filename}` — serve an image only from the project pizza asset directory.
- `POST /api/v1/orders` — create an order. Requires `Authorization: tma <raw Telegram.WebApp.initData>` and a unique `Idempotency-Key` header (keep the same key when retrying the same checkout request).
- `GET /api/v1/orders/{order_id}` — read only the authenticated user's own order; same authorization header.

Order creation accepts product ids and quantities, delivery type, `cash` or `card` as payment-on-receipt choice, optional contact phone, and delivery coordinates. The backend recalculates totals from current database prices. No endpoint initiates or confirms an online payment.

The API currently limits each tenant/user pair to 10 new checkout attempts per minute and keeps idempotency results in process memory for 24 hours. These safeguards apply only within one development process; they do not survive restarts or coordinate multiple workers. Before production, replace them with a durable shared store or a transactional database migration and verify concurrent/restart behavior. Do not run this API with multiple workers in its current form.

Telegram initData validation checks the Bot API HMAC, required signed user and `auth_date`, rejects duplicate fields and data older than one hour or more than 30 seconds in the future. The signed Telegram user id is the identity for database access; request-body identity fields are not accepted.

The current Mini App still uses the existing bot `sendData` flow. Switching it to these API endpoints is the next client integration step after API dependencies are installed and the API tests are run.
