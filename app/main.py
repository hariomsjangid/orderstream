from contextlib import asynccontextmanager
from datetime import timezone
import json
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import engine, get_session
from app.models import OrderEventRecord, OrderState
from app.repository import ConflictingEvent
from app.schemas import BatchEvents, CancelResult, EventResult, EventView, OrderEvent, OrderView
from app.service import OrderService


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    await engine.dispose()


app = FastAPI(title="Orderstream API", version="1.0.0", lifespan=lifespan)
OPENAPI_FILE = Path(__file__).resolve().parent.parent / "openapi.json"


def load_openapi():
    """Serve the checked-in OpenAPI document, including hand-authored examples."""
    if app.openapi_schema is None:
        app.openapi_schema = json.loads(OPENAPI_FILE.read_text(encoding="utf-8"))
    return app.openapi_schema


app.openapi = load_openapi


def tenant(value: str = Header(default="default", alias="X-Tenant-ID")) -> str:
    if not value.strip() or len(value) > 100:
        raise HTTPException(status_code=400, detail="X-Tenant-ID must contain 1 to 100 characters")
    return value.strip()


def order_view(row: OrderState) -> OrderView:
    return OrderView(order_id=row.order_id, status=row.status, timestamp=row.event_ts, version=row.version)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/v1/events", response_model=EventResult)
async def ingest_event(event: OrderEvent, tenant_id: str = Depends(tenant), session: AsyncSession = Depends(get_session)):
    try:
        outcome = await OrderService(session).process_event(tenant_id, event)
    except ConflictingEvent as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return EventResult(order_id=event.order_id, applied=outcome.applied, duplicate=outcome.duplicate)


@app.post("/v1/events/batch")
async def ingest_batch(body: BatchEvents, tenant_id: str = Depends(tenant), session: AsyncSession = Depends(get_session)):
    try:
        results = await OrderService(session).process_batch(tenant_id, body.events)
    except ConflictingEvent as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {
        "results": [
            {"orderId": event.order_id, "applied": outcome.applied, "duplicate": outcome.duplicate}
            for event, outcome in zip(body.events, results)
        ]
    }


@app.get("/v1/orders", response_model=list[OrderView])
async def get_orders(
    tenant_id: str = Depends(tenant),
    session: AsyncSession = Depends(get_session),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    rows = await OrderService(session).repository.active(tenant_id, limit, offset)
    return [order_view(row) for row in rows]


@app.get("/v1/orders/{order_id}", response_model=OrderView)
async def get_order(order_id: str, tenant_id: str = Depends(tenant), session: AsyncSession = Depends(get_session)):
    row = await OrderService(session).repository.get(tenant_id, order_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return order_view(row)


@app.post("/v1/orders/{order_id}/cancel", response_model=CancelResult)
async def cancel_order(order_id: str, tenant_id: str = Depends(tenant), session: AsyncSession = Depends(get_session)):
    outcome, row = await OrderService(session).cancel(tenant_id, order_id)
    if outcome == "missing":
        raise HTTPException(status_code=404, detail="Order not found")
    if outcome == "invalid":
        raise HTTPException(status_code=409, detail="Only a PLACED order can be cancelled")
    return CancelResult(
        order_id=row.order_id,
        status=row.status,
        timestamp=row.event_ts,
        version=row.version,
        already_cancelled=outcome == "already_cancelled",
    )


@app.get("/v1/orders/{order_id}/history", response_model=list[EventView])
async def get_history(order_id: str, tenant_id: str = Depends(tenant), session: AsyncSession = Depends(get_session)):
    repository = OrderService(session).repository
    if await repository.get(tenant_id, order_id) is None:
        raise HTTPException(status_code=404, detail="Order not found")
    rows = await repository.history(tenant_id, order_id)
    return [
        EventView(
            order_id=row.order_id,
            status=row.status,
            timestamp=row.event_ts,
            received_at=row.received_at.astimezone(timezone.utc).isoformat(),
        )
        for row in rows
    ]
