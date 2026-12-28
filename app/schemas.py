"""What comes in and what goes out, with Pydantic. (Milestone 2)

Table models (models.py) stay inside the app. These schemas are the public shape
of our API: they check every request and decide every answer.

Docs: https://pydantic.dev/docs/validation/latest/concepts/models/
      https://pydantic.dev/docs/validation/latest/concepts/fields/
      https://pydantic.dev/docs/validation/latest/concepts/validators/
Test: uv run python -m pytest tests/test_2_schemas.py -x
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator

# READY: the only statuses an order can have, and the ones where it stops
OrderStatus = Literal["placed", "paying", "paid", "cooking", "delivered", "failed", "cancelled"]
FINAL_STATUSES = ("delivered", "failed", "cancelled")


# ---------- Users ----------

class UserCreate(BaseModel):
    """A new customer: a clean username and a password we will hash."""

    username: Annotated[str, Field(min_length=3, max_length=20, pattern=r"^[a-z0-9_]+$")]
    password: Annotated[str, Field(min_length=8, max_length=64)]

    @field_validator("username", mode="before")
    @classmethod
    def clean_username(cls, value):
        """" Sara_1 " -> "sara_1", BEFORE the pattern is checked."""
        return value.strip().lower() if isinstance(value, str) else value


class UserPublic(BaseModel):
    """What anyone may see about a user: never the password hash."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    role: str


class Token(BaseModel):
    """The answer of POST /auth/token."""

    access_token: str
    token_type: str = "bearer"


# ---------- Menu ----------

class DishPublic(BaseModel):
    """One dish as the customer sees it: no "available" flag."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    price: int
    spicy: bool


class MenuFilter(BaseModel):
    """The query parameters of GET /menu. A typo like ?colour=red must be a 422."""

    model_config = ConfigDict(extra="forbid")

    max_price: Annotated[int | None, Field(ge=1)] = None
    spicy: bool | None = None
    search: Annotated[str | None, Field(max_length=30)] = None


# ---------- BONUS: staff change the menu ----------

class DishCreate(BaseModel):
    """A new dish, written by staff. The name is cleaned first, then checked."""

    name: Annotated[str, Field(min_length=1, max_length=50)]
    price: Annotated[int, Field(ge=1, le=100_000)]
    spicy: bool = False
    available: bool = True

    @field_validator("name", mode="before")
    @classmethod
    def strip_name(cls, value):
        """Remove the spaces people type at both ends, before the length is checked."""
        return value.strip() if isinstance(value, str) else value


class DishUpdate(BaseModel):
    """Only the fields that were sent change. Everything else keeps its value."""

    name: Annotated[str | None, Field(min_length=1, max_length=50)] = None
    price: Annotated[int | None, Field(ge=1, le=100_000)] = None
    spicy: bool | None = None
    available: bool | None = None

    @field_validator("name", mode="before")
    @classmethod
    def strip_name(cls, value):
        """Remove the spaces people type at both ends, before the length is checked."""
        if value is None:
            return None
        return value.strip() if isinstance(value, str) else value


# ---------- Orders ----------

class OrderItemIn(BaseModel):
    """One line of a new order: which dish, how many."""

    dish_id: Annotated[int, Field(ge=1)]
    quantity: Annotated[int, Field(ge=1, le=20)] = 1


class OrderCreate(BaseModel):
    """A new order: 1 to 10 dishes, each dish only once, a real address."""

    items: Annotated[list[OrderItemIn], Field(min_length=1, max_length=10)]
    address: Annotated[str, Field(min_length=10, max_length=200)]
    note: Annotated[str | None, Field(max_length=200)] = None

    @field_validator("address", mode="before")
    @classmethod
    def strip_address(cls, value):
        """Remove the spaces people type at both ends, before the length is checked."""
        return value.strip() if isinstance(value, str) else value

    @field_validator("items")
    @classmethod
    def no_repeated_dishes(cls, items: list[OrderItemIn]) -> list[OrderItemIn]:
        seen: set[int] = set()
        for item in items:
            if item.dish_id in seen:
                raise ValueError("Each dish may appear only once in an order")
            seen.add(item.dish_id)
        return items


class OrderItemPublic(BaseModel):
    """One line of an order as it is stored: the price of the day."""

    model_config = ConfigDict(from_attributes=True)

    dish_id: int
    dish_name: str
    quantity: int
    unit_price: int
    line_total: int


class OrderPublic(BaseModel):
    """An order as its owner (or staff) sees it: no user_id, no secrets."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    status: OrderStatus
    total: int
    address: str
    note: str | None
    delivery_minutes: int | None
    created_at: datetime
    items: list[OrderItemPublic]

    @computed_field
    @property
    def item_count(self) -> int:
        """How many dishes are in this order (nobody types this in)."""
        return sum(item.quantity for item in self.items)


class StatusEvent(BaseModel):
    """One message of the live stream: where is the order now?"""

    order_id: int
    status: OrderStatus
    delivery_minutes: int | None = None


# ---------- Kitchen and reports ----------

class CookStarted(BaseModel):
    """The kitchen answered 202: this many orders are waiting."""

    waiting: int


class SalesReport(BaseModel):
    """Staff only: how much did the dhaba sell?"""

    orders: int
    by_status: dict[str, int]
    revenue: int
    best_seller: str | None
