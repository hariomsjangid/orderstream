import time

from sqlalchemy.ext.asyncio import AsyncSession

from app.repository import EventOutcome, OrderRepository
from app.schemas import OrderEvent


class OrderService:
    def __init__(self, session: AsyncSession):
        self.repository = OrderRepository(session)
        self.session = session

    async def process_event(self, tenant_id: str, event: OrderEvent) -> EventOutcome:
        outcome = await self.repository.apply_event(tenant_id, event)
        await self.session.commit()
        return outcome

    async def process_batch(self, tenant_id: str, events: list[OrderEvent]):
        try:
            outcomes = [await self.repository.apply_event(tenant_id, event) for event in events]
            await self.session.commit()
            return outcomes
        except Exception:
            await self.session.rollback()
            raise

    async def cancel(self, tenant_id: str, order_id: str):
        outcome, row = await self.repository.cancel(
            tenant_id, order_id, max(int(time.time() * 1000), 0)
        )
        if outcome in {"missing", "invalid"}:
            await self.session.rollback()
            return outcome, row
        await self.session.commit()
        return outcome, row
