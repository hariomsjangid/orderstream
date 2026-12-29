from pydantic import BaseModel, ConfigDict, Field

from app.models import OrderStatus


class OrderEvent(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    order_id: str = Field(alias="orderId", min_length=1, max_length=100)
    status: OrderStatus
    timestamp: int = Field(ge=0)


class BatchEvents(BaseModel):
    events: list[OrderEvent] = Field(min_length=1, max_length=500)


class EventResult(BaseModel):
    order_id: str = Field(serialization_alias="orderId")
    applied: bool
    duplicate: bool


class OrderView(BaseModel):
    order_id: str = Field(serialization_alias="orderId")
    status: OrderStatus
    timestamp: int
    version: int


class EventView(BaseModel):
    order_id: str = Field(serialization_alias="orderId")
    status: OrderStatus
    timestamp: int
    received_at: str


class CancelResult(OrderView):
    cancelled: bool = True
    already_cancelled: bool = Field(default=False, serialization_alias="alreadyCancelled")
