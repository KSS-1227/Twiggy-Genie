from decimal import Decimal
from pathlib import Path

import pytest

from app.core.money import to_paise, to_rupees
from app.ingestion.files import intents, load
from app.ingestion.records import Dataset, DishRecord
from app.ingestion.synthetic import generate

FIXTURES = Path(__file__).resolve().parents[3] / "data" / "fixtures"


def test_money():
    assert to_paise(" ₹ 499.99 ") == 49999
    assert to_paise(Decimal("0.07")) == 7
    assert to_rupees(200001) == Decimal("2000.01")
    for bad in ("1.001", -1, "NaN", 2.2, True, "1e10", 2**63):
        with pytest.raises((TypeError, ValueError)):
            to_paise(bad)


def test_normalization():
    data = load(FIXTURES, "json")
    assert data == load(FIXTURES, "csv")
    rice, thali = data.dishes
    assert rice.external_id == "001" and rice.price_paise == 9950
    assert rice.allergens == [] and thali.allergens is None and thali.diet is None
    assert intents(FIXTURES / "intents.json")[0].external_id == "intent-1"
    row = rice.model_dump()
    row.update(allergens=["Milk", "  Peanut ", "peanuts"], spice=" Hot ")
    parsed = DishRecord(**row)
    assert parsed.allergens == ["dairy", "peanuts"] and parsed.spice == "spicy"


@pytest.mark.parametrize(
    "change",
    [
        {"jain": "maybe"},
        {"diet": "nonveg"},
        {"diet": None},
        {"diet": "veg or egg"},
        {"allergens": "none"},
        {"allergens": ["unknown"]},
        {"allergens": ["egg"]},
        {"price_paise": -10},
        {"prep_minutes": 0},
        {"available": 2},
    ],
)
def test_unsafe_record(change):
    row = load(FIXTURES, "json").dishes[0].model_dump()
    with pytest.raises(ValueError):
        DishRecord.model_validate(row | change)


def test_batch_identity():
    data = load(FIXTURES, "json").model_dump()
    for change in (
        {"restaurant_external_id": "missing"},
        {"external_id": "002"},
        {"source": "official"},
    ):
        with pytest.raises(ValueError):
            Dataset.model_validate(
                data | {"dishes": [data["dishes"][0] | change, data["dishes"][1]]}
            )


def test_deterministic_generation():
    data = generate()
    assert data == generate()
    assert len(data.restaurants) == 120 and len(data.dishes) == 3000
    assert len({tuple(r.cuisines) for r in data.restaurants}) > 1
    assert {d.diet for d in data.dishes} == {"veg", "nonveg", "egg", None}
    assert all(d.diet == "veg" for d in data.dishes if d.jain)
    assert any(not r.available for r in data.restaurants)
    assert {49900, 50000, 50100, 200000, 200100} <= {d.price_paise for d in data.dishes}
