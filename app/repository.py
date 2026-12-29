from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import OrderEventRecord, OrderState, OrderStatus
from app.schemas import OrderEvent


class ConflictingEvent(ValueError):
    """Two different statuses were received for one order timestamp."""


@dataclass(frozen=True)
class EventOutcome:
    applied: bool
    duplicate: bool


class OrderRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def _lock_order(self, tenant_id: str, order_id: str) -> None:
        # Also serializes first-event writes, where there is no row to lock yet.
        lock_key = f"{tenant_id}:{order_id}"
        await self.session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(lock_key, 0))))

    async def apply_event(self, tenant_id: str, event: OrderEvent) -> EventOutcome:
        await self._lock_order(tenant_id, event.order_id)
        same_time_statuses = list(await self.session.scalars(
            select(OrderEventRecord.status).where(
                OrderEventRecord.tenant_id == tenant_id,
                OrderEventRecord.order_id == event.order_id,
                OrderEventRecord.event_ts == event.timestamp,
            )
        ))
        if same_time_statuses:
            if any(event_status != event.status.value for event_status in same_time_statuses):
                raise ConflictingEvent("Conflicting events at the same timestamp")
            return EventOutcome(applied=False, duplicate=True)

        same_time = await self.session.scalar(
            select(OrderState).where(
                OrderState.tenant_id == tenant_id,
                OrderState.order_id == event.order_id,
                OrderState.event_ts == event.timestamp,
            ).with_for_update()
        )
        if same_time is not None:
            if same_time.status != event.status.value:
                raise ConflictingEvent("Conflicting events at the same timestamp")
            return EventOutcome(applied=False, duplicate=True)

        history_stmt = (
            insert(OrderEventRecord)
            .values(tenant_id=tenant_id, order_id=event.order_id, status=event.status.value, event_ts=event.timestamp)
            .on_conflict_do_nothing(constraint="uq_order_event_identity")
        )
        history_result = await self.session.execute(history_stmt)
        if history_result.rowcount == 0:
            return EventOutcome(applied=False, duplicate=True)

        state_stmt = insert(OrderState).values(
            tenant_id=tenant_id,
            order_id=event.order_id,
            status=event.status.value,
            event_ts=event.timestamp,
            version=1,
        )
        excluded = state_stmt.excluded
        state_stmt = state_stmt.on_conflict_do_update(
            index_elements=[OrderState.tenant_id, OrderState.order_id],
            set_={"status": excluded.status, "event_ts": excluded.event_ts, "version": OrderState.version + 1},
            where=excluded.event_ts > OrderState.event_ts,
        )
        result = await self.session.execute(state_stmt)
        return EventOutcome(applied=result.rowcount == 1, duplicate=False)

    async def get(self, tenant_id: str, order_id: str) -> OrderState | None:
        return await self.session.scalar(
            select(OrderState).where(OrderState.tenant_id == tenant_id, OrderState.order_id == order_id)
        )

    async def active(self, tenant_id: str, limit: int, offset: int) -> list[OrderState]:
        result = await self.session.scalars(
            select(OrderState)
            .where(OrderState.tenant_id == tenant_id, OrderState.status != OrderStatus.CANCELLED.value)
            .order_by(OrderState.order_id)
            .limit(limit)
            .offset(offset)
        )
        return list(result)

    async def history(self, tenant_id: str, order_id: str) -> list[OrderEventRecord]:
        result = await self.session.scalars(
            select(OrderEventRecord)
            .where(OrderEventRecord.tenant_id == tenant_id, OrderEventRecord.order_id == order_id)
            .order_by(OrderEventRecord.event_ts, OrderEventRecord.id)
        )
        return list(result)

    async def cancel(self, tenant_id: str, order_id: str, timestamp: int | None = None) -> tuple[str, OrderState | None]:
        await self._lock_order(tenant_id, order_id)
        current = await self.session.scalar(
            select(OrderState).where(OrderState.tenant_id == tenant_id, OrderState.order_id == order_id).with_for_update()
        )
        if current is None:
            return "missing", None
        if current.status == OrderStatus.CANCELLED.value:
            return "already_cancelled", current
        if current.status != OrderStatus.PLACED.value:
            return "invalid", current
        timestamp = max(timestamp or 0, current.event_ts + 1)
        current.status = OrderStatus.CANCELLED.value
        current.event_ts = timestamp
        current.version += 1
        self.session.add(OrderEventRecord(tenant_id=tenant_id, order_id=order_id, status=OrderStatus.CANCELLED.value, event_ts=timestamp))
        await self.session.flush()
        return "cancelled", current
