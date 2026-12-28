"""GET /menu and GET /menu/{dish_id}, plus the BONUS staff endpoints
POST /menu and PATCH /menu/{dish_id}. (Milestone 3 + Bonus)

Docs: https://fastapi.tiangolo.com/tutorial/query-param-models/
      https://fastapi.tiangolo.com/tutorial/path-params-numeric-validations/
      https://fastapi.tiangolo.com/tutorial/response-model/
"""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query, status
from sqlmodel import col, select

from app.database import SessionDep
from app.models import Dish
from app.schemas import DishCreate, DishPublic, DishUpdate, MenuFilter
from app.security import StaffUser

router = APIRouter(prefix="/menu", tags=["menu"])


@router.get("")
def read_menu(filters: Annotated[MenuFilter, Query()], session: SessionDep) -> list[DishPublic]:
    """Dishes we sell today, sorted by name. Only the filters that were given apply."""
    # Start with what we sell: never the sold-out dishes (Nihari today).
    query = select(Dish).where(Dish.available == True)  # noqa: E712 - SQL needs ==

    # One .where() per filter that was given (None means "not given").
    if filters.max_price is not None:
        query = query.where(Dish.price <= filters.max_price)
    if filters.spicy is not None:
        query = query.where(Dish.spicy == filters.spicy)
    if filters.search is not None:
        query = query.where(col(Dish.name).icontains(filters.search))  # ignores capitals

    # The return type list[DishPublic] removes "available" from the answer.
    return session.exec(query.order_by(Dish.name)).all()


@router.get("/{dish_id}")
def read_dish(dish_id: Annotated[int, Path(ge=1)], session: SessionDep) -> DishPublic:
    """One dish. Unknown or sold out? The same 404: we do not sell it (here)."""
    dish = session.get(Dish, dish_id)
    if dish is None or not dish.available:
        raise HTTPException(status_code=404, detail="Dish not found")
    return dish


# ---------- BONUS: staff change the menu (staff only, 401/403 otherwise) ----------

@router.post("", status_code=status.HTTP_201_CREATED)
def create_dish(dish_in: DishCreate, staff: StaffUser, session: SessionDep) -> DishPublic:
    """Staff add a dish. The price comes from staff here (they own the menu)."""
    # A second dish with the same name would confuse the menu: refuse it.
    same_name = session.exec(select(Dish).where(col(Dish.name) == dish_in.name)).first()
    if same_name is not None:
        raise HTTPException(status_code=409, detail="A dish with that name already exists")

    dish = Dish(name=dish_in.name, price=dish_in.price, spicy=dish_in.spicy, available=dish_in.available)
    session.add(dish)
    session.commit()
    session.refresh(dish)
    return dish


@router.patch("/{dish_id}")
def update_dish(
    dish_id: Annotated[int, Path(ge=1)],
    dish_in: DishUpdate,
    staff: StaffUser,
    session: SessionDep,
) -> DishPublic:
    """Staff change a dish. Only the fields that were sent are written."""
    dish = session.get(Dish, dish_id)
    if dish is None:
        raise HTTPException(status_code=404, detail="Dish not found")

    # exclude_unset: a PATCH with only {"available": false} must not wipe the price.
    changes = dish_in.model_dump(exclude_unset=True)

    if "name" in changes:
        same_name = session.exec(
            select(Dish).where(col(Dish.name) == changes["name"], Dish.id != dish_id)
        ).first()
        if same_name is not None:
            raise HTTPException(status_code=409, detail="A dish with that name already exists")

    for field, value in changes.items():
        setattr(dish, field, value)
    session.add(dish)
    session.commit()
    session.refresh(dish)
    return dish
