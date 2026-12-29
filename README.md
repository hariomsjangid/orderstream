# Orderstream

A persistent, tenant-scoped order event API built with FastAPI and PostgreSQL. PostgreSQL stores both the current order projection and an append-only event history. Event timestamps are Unix milliseconds; newer events update the projection, older events remain in history, and a conflicting status at an already-seen timestamp returns `409`.

## Run locally

Requirements: Python 3.10+ and PostgreSQL 14+.

```sh
uv sync
cp .env.example .env
```

Set `DATABASE_URL` in `.env` for your local PostgreSQL role and database. Then create/update the database schema through Alembic migrations:

```sh
uv run alembic upgrade head
```

Start the API:

```sh
uv run --no-sync uvicorn app.main:app --reload
```

Interactive API documentation is at <http://localhost:8000/docs>; health check at <http://localhost:8000/health>.
The interactive docs use the checked-in [openapi.json](openapi.json); update that file when you want to change Swagger examples without changing request validation models.

## API

All endpoints accept `X-Tenant-ID` (defaults to `default`). Tenant IDs are part of all database keys and queries.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `POST` | `/v1/events` | Ingest one event |
| `POST` | `/v1/events/batch` | Atomically ingest 1–500 events |
| `GET` | `/v1/orders` | List non-cancelled orders (`limit`, `offset`) |
| `GET` | `/v1/orders/{order_id}` | Get current status |
| `POST` | `/v1/orders/{order_id}/cancel` | Cancel a placed order |
| `GET` | `/v1/orders/{order_id}/history` | List accepted events in timestamp order |

An event body uses camel-case `orderId`:

```json
{"orderId":"ord-123","status":"PLACED","timestamp":1735689600000}
```

For batch requests, wrap the events in an `events` array. Event identity is `(tenant, orderId, timestamp, status)`: repeating an event does not add another history row. The response's `duplicate` field identifies a retry; `applied` is true only when that event changed the latest-state projection. A newly accepted but out-of-order event can therefore return `applied: false, duplicate: false` while still appearing in history. Different statuses at the same order timestamp return `409`.

Only `PLACED` orders can be cancelled. Cancellation is appended to history with a server-generated millisecond timestamp. Repeating cancellation returns the existing cancelled order with `alreadyCancelled: true`, without creating another history event. PostgreSQL advisory transaction locks serialize concurrent writes for the same tenant and order.

## Data model

- `order_state` has one row per `(tenant_id, order_id)`, with current status, event timestamp, and monotonically increasing version.
- `order_events` is the durable history, with a uniqueness key that makes duplicate event delivery safe.
- The state projection uses PostgreSQL `INSERT … ON CONFLICT … DO UPDATE` with a strictly newer timestamp guard. Batch requests use one transaction and roll back entirely on a conflict.

The service assumes event timestamps are authoritative ordering values and that equal timestamp/status repeats represent duplicate delivery. Authentication, tenant provisioning, and rate limiting are deployment concerns and are not included in this starter.

## Schema migrations

Alembic manages schema changes. After changing SQLAlchemy models, create a migration with `uv run alembic revision --autogenerate -m "describe change"`, inspect the generated file under `migrations/versions/`, and apply it with `uv run alembic upgrade head`. Use `uv run alembic downgrade -1` to roll back one revision where its downgrade is safe.
