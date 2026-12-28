"""Place, list, read, cancel and watch orders. (Milestones 5 and 7)

Docs: https://fastapi.tiangolo.com/tutorial/body/
      https://fastapi.tiangolo.com/tutorial/dependencies/sub-dependencies/
      https://fastapi.tiangolo.com/tutorial/server-sent-events/
"""

import asyncio
import time
from collections.abc import AsyncIterable
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status
from fastapi.sse import EventSourceResponse, ServerSentEvent
from sqlalchemy import update
from sqlmodel import Session, col, select

from app.config import get_settings
from app.database import SessionDep, engine
from app.errors import BadOrder, CannotCancel, OrderNotFound
from app.models import Dish, Order, OrderItem
from app.schemas import FINAL_STATUSES, OrderCreate, OrderPublic, OrderStatus, StatusEvent
from app.security import CurrentUser

router = APIRouter(prefix="/orders", tags=["orders"])


def get_owned_order(order_id: Annotated[int, Path(ge=1)], user: CurrentUser, session: SessionDep) -> Order:
    """A dependency: the order, if it is yours (staff may see all). Otherwise 404, never 403:
    a stranger must not even learn that the order exists."""
    order = session.get(Order, order_id)
    if order is None or (order.user_id != user.id and user.role != "staff"):
        raise OrderNotFound()
    return order


OwnedOrder = Annotated[Order, Depends(get_owned_order)]


@router.post("", status_code=status.HTTP_201_CREATED)
def place_order(data: OrderCreate, user: CurrentUser, session: SessionDep) -> OrderPublic:
    """A new order. Every price comes from OUR database, never from the request."""
    wanted = [item.dish_id for item in data.items]
    # ONE query for all the dishes of the order, instead of one per dish.
    dishes = {dish.id: dish for dish in session.exec(select(Dish).where(col(Dish.id).in_(wanted))).all()}

    order = Order(user_id=user.id, address=data.address, note=data.note)
    for item in data.items:
        dish = dishes.get(item.dish_id)
        if dish is None:
            raise BadOrder(f"We do not sell dish {item.dish_id}")
        if not dish.available:
            raise BadOrder(f"{dish.name} is sold out today")
        order.items.append(
            OrderItem(
                dish_id=dish.id,
                dish_name=dish.name,
                quantity=item.quantity,
                unit_price=dish.price,          # the price of today, saved for later
                line_total=dish.price * item.quantity,
            )
        )
    order.total = sum(item.line_total for item in order.items)

    session.add(order)
    session.commit()
    session.refresh(order)  # now order.id and order.items are complete
    return OrderPublic.model_validate(order)


@router.get("")
def list_orders(
    user: CurrentUser,
    session: SessionDep,
    order_status: Annotated[OrderStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[OrderPublic]:
    """My orders only, newest first, with paging and an optional status filter."""
    query = select(Order).where(Order.user_id == user.id)
    if order_status is not None:
        query = query.where(Order.status == order_status)
    query = query.order_by(Order.created_at.desc(), Order.id.desc()).limit(limit).offset(offset)
    return [OrderPublic.model_validate(order) for order in session.exec(query).all()]


@router.get("/{order_id}")
def read_order(order: OwnedOrder) -> OrderPublic:
    """One order: mine, or any order if I am staff. Someone else's: 404."""
    return OrderPublic.model_validate(order)


@router.post("/{order_id}/cancel")
def cancel_order(order: OwnedOrder, session: SessionDep) -> OrderPublic:
    """Cancel, but only while it is still "placed" — the kitchen may take it at any moment."""
    # One conditional command: the check and the change happen together in the database.
    result = session.execute(
        update(Order)
        .where(Order.id == order.id, Order.status == "placed")
        .values(status="cancelled")
    )
    session.commit()
    if result.rowcount != 1:
        raise CannotCancel()  # it was not "placed" any more (already cooking, delivered, ...)
    session.refresh(order)
    return OrderPublic.model_validate(order)


def current_status(order_id: int) -> StatusEvent:
    """READY. A NEW session each time, so we always read the latest status."""
    with Session(engine) as session:
        order = session.get(Order, order_id)
        return StatusEvent(order_id=order.id, status=order.status, delivery_minutes=order.delivery_minutes)


@router.get("/{order_id}/events", response_class=EventSourceResponse)
async def order_events(order: OwnedOrder) -> AsyncIterable[ServerSentEvent]:
    """Live status: the stream stays open and sends a message whenever it changes."""
    settings = get_settings()
    deadline = time.monotonic() + settings.events_max_seconds
    last: StatusEvent | None = None

    while time.monotonic() < deadline:
        event = current_status(order.id)  # a NEW session: always the latest status
        if event != last:
            # data is a Pydantic model: FastAPI sends it as JSON ({"order_id": ...})
            yield ServerSentEvent(data=event, event="status")
            last = event
        if event.status in FINAL_STATUSES:  # delivered, failed or cancelled: nothing more
            return
        await asyncio.sleep(settings.poll_seconds)
