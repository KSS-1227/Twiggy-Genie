from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.agent.transport import ToolFailure
from app.agent.types import Answer
from app.agent.workflow import Turn
from app.schemas.identity import NewAddress, Principal
from app.services import checkout
from app.services.cart_rules import Basket, CartError, Limits, Product, Selection
from app.services.checkout import destination
from app.services.delivery import Location, delivery_city, locate
from app.services.orders import OrderError


class View:
    validation_issues = ()
    eligible_for_checkout = True
    estimated_delivery_minutes = 24
    total = Decimal("228.00")
    requires_extra_confirmation = False

    def model_dump(self, mode=None):
        return {"total": "228.00", "eligible_for_checkout": True}


def basket(item_id):
    return SimpleNamespace(
        profile=SimpleNamespace(
            diet="veg", allergens=["peanuts"], city="Mumbai", default_budget_paise=30000
        ),
        products={item_id: SimpleNamespace(dish=SimpleNamespace(price_paise=22800))},
        evaluate=lambda *_: View(),
    )


@pytest.mark.asyncio
async def test_evaluation_user_gets_city_fallback_but_regular_user_requires_saved_address():
    db = SimpleNamespace(scalar=AsyncMock(return_value=None))
    user_id = uuid4()
    data = SimpleNamespace(
        location=SimpleNamespace(point=(19.07, 72.87)),
        profile=SimpleNamespace(city="Mumbai"),
    )
    evaluation = await destination(
        db, Principal(user_id=user_id, user_type="evaluation"), data
    )
    regular = await destination(
        db, Principal(user_id=user_id, user_type="regular"), data
    )
    assert evaluation.simulated and evaluation.city == "Mumbai"
    assert regular is None


@pytest.mark.asyncio
async def test_regular_checkout_requires_default_address_and_succeeds_with_one(monkeypatch):
    item_id = uuid4()
    user = Principal(user_id=uuid4(), user_type="regular")
    cart = SimpleNamespace(budget_paise=30000, max_eta_minutes=None, deliver_by=None)
    rows = {item_id: SimpleNamespace(id=item_id, quantity=1)}
    monkeypatch.setattr(checkout, "load_basket", AsyncMock(return_value=basket(item_id)))
    monkeypatch.setattr(checkout, "destination", AsyncMock(return_value=None))

    with pytest.raises(OrderError) as missing:
        await checkout.verify_cart(None, user, cart, rows, None, lambda: None)
    assert missing.value.code == "DELIVERY_ADDRESS_REQUIRED"

    target = SimpleNamespace(
        model_dump=lambda mode=None: {"city": "Mumbai", "simulated": False}
    )
    monkeypatch.setattr(checkout, "destination", AsyncMock(return_value=target))
    view, destination, snapshot = await checkout.verify_cart(
        None, user, cart, rows, None, lambda: None
    )
    assert view.eligible_for_checkout and destination is target
    assert snapshot["profile"]["allergens"] == ["peanuts"]


def test_checkout_error_tells_user_to_add_delivery_address():
    turn = Turn.__new__(Turn)
    turn.answer = Answer(conversation_id=uuid4(), message="")
    turn.failure(ToolFailure("DELIVERY_ADDRESS_REQUIRED"))
    assert "default delivery address" in turn.answer.message
    assert "cart is unchanged" in turn.answer.message


def test_address_coordinates_are_validated_by_api_schema():
    valid = NewAddress(
        label="Home",
        details="Near station",
        city="Mumbai",
        latitude=19.076,
        longitude=72.8777,
    )
    assert float(valid.latitude) == 19.076
    with pytest.raises(ValueError):
        NewAddress(
            label="Home",
            details="Near station",
            city="Mumbai",
            latitude=90.1,
            longitude=72.8777,
        )


def test_city_reference_address_remains_marked_as_estimated():
    address = SimpleNamespace(city="Mumbai", latitude=19.076, longitude=72.8777)
    location = locate(
        SimpleNamespace(latitude=None, longitude=None),
        "mumbai",
        address,
        {"Mumbai": (19.076, 72.8777)},
        [],
    )
    assert location.source == "city_reference" and location.estimated


def eta_view(point, limit=30):
    dish_id = uuid4()
    restaurant_id = uuid4()
    restaurant = SimpleNamespace(
        id=restaurant_id,
        name="Kitchen",
        city="Mumbai",
        retired_at=None,
        available=True,
        hours=None,
        latitude=19.0,
        longitude=73.0,
    )
    dish = SimpleNamespace(
        id=dish_id,
        restaurant_id=restaurant_id,
        price_paise=15000,
        name="Meal",
        available=True,
        diet="veg",
        jain=False,
        allergens=[],
        prep_minutes=10,
    )
    basket = Basket(
        profile=SimpleNamespace(
            diet="veg", allergens=[], default_budget_paise=30000
        ),
        products={dish_id: Product(dish, restaurant, None)},
        location=Location(point, "address" if point else "unknown"),
        city="mumbai",
        now=datetime(2026, 1, 1, tzinfo=UTC),
        speed=30,
        quantity_limit=10,
    )
    cart = SimpleNamespace(id=uuid4(), version=1, restaurant_id=None)
    view = basket.evaluate(
        cart,
        {dish_id: Selection(uuid4(), 1)},
        Limits(None, limit, None),
    )
    return view


def test_unknown_eta_is_not_reported_as_a_missed_deadline():
    view = eta_view(None)
    assert view.estimated_delivery_minutes is None
    assert [issue.code for issue in view.validation_issues] == ["ETA_UNKNOWN"]


@pytest.mark.asyncio
async def test_checkout_returns_eta_unknown_when_saved_location_cannot_be_estimated(
    monkeypatch,
):
    item_id = uuid4()
    view = eta_view(None)
    loaded = SimpleNamespace(
        profile=SimpleNamespace(
            diet="veg", allergens=[], city="Mumbai", default_budget_paise=30000
        ),
        products={item_id: SimpleNamespace(dish=SimpleNamespace(price_paise=15000))},
        now=datetime(2026, 1, 1, tzinfo=UTC),
        evaluate=lambda *_: view,
    )
    target = SimpleNamespace(
        model_dump=lambda mode=None: {"city": "Mumbai", "simulated": False}
    )
    monkeypatch.setattr(checkout, "load_basket", AsyncMock(return_value=loaded))
    monkeypatch.setattr(checkout, "destination", AsyncMock(return_value=target))
    cart = SimpleNamespace(budget_paise=30000, max_eta_minutes=30, deliver_by=None)
    rows = {item_id: SimpleNamespace(id=item_id, quantity=1)}

    with pytest.raises(CartError) as result:
        await checkout.verify_cart(None, Principal(user_id=uuid4(), user_type="regular"), cart, rows, None, lambda: loaded.now)
    assert result.value.code == "ETA_UNKNOWN"


def test_known_eta_within_limit_remains_eligible():
    view = eta_view((19.0, 73.0))
    assert view.estimated_delivery_minutes == 10
    assert view.eligible_for_checkout
    assert not view.validation_issues


def test_known_eta_over_limit_reports_measured_eta():
    view = eta_view((19.0, 73.1))
    assert view.estimated_delivery_minutes == 32
    assert [issue.code for issue in view.validation_issues] == ["ETA_EXCEEDED"]


def test_saved_address_city_takes_precedence_for_shared_delivery_resolution():
    assert delivery_city("Pune", "Mumbai") == "mumbai"
    assert delivery_city("Pune", "Mumbai", "Nashik") == "nashik"


def test_eta_errors_explain_unknown_and_over_limit_cases():
    turn = Turn.__new__(Turn)
    turn.answer = Answer(conversation_id=uuid4(), message="")
    turn.failure(
        ToolFailure(
            "ETA_EXCEEDED",
            {"estimated_delivery_minutes": 33, "eta_limit_minutes": 30},
        )
    )
    assert "33 minutes" in turn.answer.message and "30-minute limit" in turn.answer.message
    assert turn.answer.clarification and "faster option" in turn.answer.message

    turn.answer = Answer(conversation_id=uuid4(), message="")
    turn.failure(ToolFailure("ETA_UNKNOWN"))
    assert "confirm or update your delivery location" in turn.answer.message

