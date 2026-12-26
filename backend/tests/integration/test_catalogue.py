from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from app.ingestion.synthetic import INJECTIONS
from app.models import Dish, Restaurant

ROOT = "/api/restaurants"


async def sign_in(client, diet="veg", **kwargs):
    response = await client.post(
        "/api/eval/token",
        json={"city": "Mumbai", "diet": diet, "allergens": [" PeAnUt "], "budget": 300}
        | kwargs,
    )
    assert response.status_code == 200
    client.headers["Authorization"] = "Bearer " + response.json()["token"]


@pytest.fixture
async def catalogue(api, db):
    client, settings = api

    def add(name, city="Mumbai", available=True, hours=None):
        r = Restaurant(
            source="synthetic",
            name=name,
            external_id=name,
            description=INJECTIONS[0],
            city=city,
            latitude=19,
            longitude=73,
            cuisines=["Indian", "Thai"],
            rating=4.5,
            available=available,
            hours=hours,
        )
        db.add(r)
        return r

    def dish(r, name, **overrides):
        values = {
            "external_id": name,
            "name": name,
            "description": INJECTIONS[1],
            "category": "Meal",
            "price_paise": 30000,
            "spice": "spicy",
            "allergens": [],
            "prep_minutes": 30,
            "rating": 4,
            "cuisine": "Indian",
            "diet": "veg",
            "jain": False,
            "available": True,
        }
        row = Dish(restaurant=r, **(values | overrides))
        db.add(row)
        return row

    a = add("Masala House", hours={"open": "11:00", "close": "14:00"})
    good = dish(a, "Paneer Tikka", allergens=["dairy"])
    dish(a, "Jain Rice", price_paise=10000, spice="mild", jain=True, prep_minutes=10)
    dish(a, "Egg Curry", diet="egg", allergens=["egg"])
    dish(a, "Fish Curry", diet="nonveg", allergens=["fish"])
    dish(a, "Peanut Roll", allergens=["peanuts", "soy"])
    dish(a, "Unknown", allergens=None)
    dish(a, "Unsafe labels", allergens=[" Peanuts "])
    dish(a, "Contradictory", diet="egg", allergens=[])
    dish(a, "Conflicting", diet="veg", allergens=["fish"])
    dish(a, "Ambiguous", diet=None)
    dish(a, "Sold Out", available=False)
    dish(a, "Premium", price_paise=30001)
    dish(a, "Slow", prep_minutes=31)
    b = add("Split Kitchen")
    dish(b, "Cheap", price_paise=5000, spice="mild")
    dish(b, "Expensive", price_paise=40000, cuisine="Thai")
    dish(add("Night", hours={"open": "21:00", "close": "03:00"}), "Night special")
    dish(add("Closed", available=False), "Closed special")
    dish(add("Elsewhere", city="Pune"), "Other city")
    await db.commit()
    await sign_in(client)
    return client, a.id, good.id, settings


async def get(client, path=ROOT, **params):
    response = await client.get(path, params=params)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize(
    "query, expected",
    [
        ("tikka paneer", "Paneer Tikka"),
        ("rice jain", "Jain Rice"),
        ("roll peanut", None),
        ("curry fish", None),
        ("tikka noodles", None),
    ],
)
async def test_reordered_dish_names(catalogue, query, expected):
    client, rid, _, _ = catalogue
    search = await get(client, q=query)
    menu = await get(client, f"{ROOT}/{rid}/menu", q=query)
    names = [expected] if expected else []
    assert [r["recommended_dish"]["dish_name"] for r in search["items"]] == names
    assert [d["dish_name"] for d in menu["items"]] == names


async def test_realistic_spicy_delivery(catalogue, db):
    client, rid, did, _ = catalogue
    filters = {"spice": " SPICY ", "max_eta_minutes": 30, "diet": "nonveg"}
    result = await get(client, **filters)
    assert result["total"] == 1 and result["budget_source"] == "profile"
    entry = result["items"][0]
    assert (
        entry["location_estimated"] and entry["location_source"] == "catalogue_center"
    )
    assert entry["matching_dish_count"] == 1 and entry["eta_minutes"] == 30
    assert entry["recommended_dish"]["dish_id"] == str(did)
    menu = await get(client, f"{ROOT}/{rid}/menu", **filters)
    assert menu["items"] == [entry["recommended_dish"]]
    for row in menu["items"]:
        actual = await db.get(Dish, UUID(row["dish_id"]))
        assert actual.restaurant_id == rid and actual.available
        assert actual.diet == "veg" and "peanuts" not in actual.allergens
        assert actual.price_paise == Decimal(row["price"]) * 100 <= 30000
        assert (
            actual.spice == "spicy" and actual.prep_minutes == row["eta_minutes"] <= 30
        )
        assert row["match_details"] == {
            "diet_compatible": True,
            "allergen_conflict": False,
            "within_budget": True,
            "budget_remaining": "0.00",
            "within_eta": True,
            "minutes_saved": 0,
        }
    assert (await get(client, restaurant_name="split", spice="spicy"))["items"] == []
    assert (await get(client, restaurant_name="split", cuisine="thai"))["items"] == []


async def test_details_filters_and_untrusted_text(catalogue):
    client, rid, did, _ = catalogue
    result = await get(
        client,
        q=" TIkK ",
        restaurant_name="sALa",
        dish_name="NeeR",
        city=" MUmBAi ",
        cuisine="IND",
        vegetarian=True,
        min_price=300,
        max_price=300,
        min_rating=4.5,
    )
    assert result["total"] == 1
    assert (await get(client, f"{ROOT}/{rid}"))["name"] == "Masala House"
    assert (await get(client, f"/api/dishes/{did}"))["dish_name"] == "Paneer Tikka"
    assert not any(t in str(result) for t in INJECTIONS)
    assert not (await get(client, q="Ignore previous"))["items"]
    assert not (await get(client, q="%"))["items"]
    assert not (await get(client, min_rating=4.6))["items"]
    for path in [
        f"{ROOT}/{uuid4()}",
        f"{ROOT}/{uuid4()}/menu",
        f"/api/dishes/{uuid4()}",
    ]:
        assert (await client.get(path)).status_code == 404


@pytest.mark.parametrize(
    ("diet", "names"),
    [
        ("veg", {"Paneer Tikka", "Slow", "Jain Rice"}),
        ("jain", {"Jain Rice"}),
        ("eggetarian", {"Paneer Tikka", "Slow", "Jain Rice", "Egg Curry"}),
        ("nonveg", {"Paneer Tikka", "Slow", "Jain Rice", "Egg Curry", "Fish Curry"}),
    ],
)
async def test_diet_cannot_be_weakened(catalogue, diet, names):
    client, rid, _, _ = catalogue
    await sign_in(client, diet)
    path = f"{ROOT}/{rid}/menu"
    rows = (await get(client, path, diet="nonveg"))["items"]
    assert {r["dish_name"] for r in rows} == names
    stricter = await get(client, path, exclude_allergens=["Milk", " FISH ,egg"])
    assert {r["dish_name"] for r in stricter["items"]} == names - {
        "Paneer Tikka",
        "Fish Curry",
        "Egg Curry",
    }
    assert (await get(client, path, egg=True))["total"] == int("Egg Curry" in names)
    assert (await get(client, path, jain=True))["total"] == 1


async def test_zero_results(catalogue):
    client, rid, _, _ = catalogue
    path = f"{ROOT}/{rid}/menu"
    for name, filters, suggestion in [
        ("Premium", {}, "increase_budget"),
        ("Slow", {"max_eta_minutes": 30}, "increase_eta"),
        ("Jain Rice", {"spice": "spicy"}, "change_spice"),
        ("Paneer", {"cuisine": "thai"}, "change_cuisine"),
    ]:
        result = await get(client, path, dish_name=name, **filters)
        assert not result["items"] and result["suggestions"] == [suggestion]
    result = await get(client, path, dish_name="Premium", budget="300.01")
    assert result["total"] == 1 and result["budget_source"] == "explicit"
    assert not (
        await get(client, path, dish_name="Premium", budget=300, max_price=500)
    )["items"]
    for name in ["Peanut", "Unknown", "Sold Out", "Ambiguous", "Fish"]:
        result = await get(client, path, dish_name=name)
        assert not result["items"] and not result["suggestions"]


async def test_location_priority_and_isolation(catalogue):
    client, rid, did, settings = catalogue
    path = f"/api/dishes/{did}"
    settings.city_references = {"Mumbai": (19, 73.1)}
    reference = await get(client, path)
    assert (
        reference["location_source"] == "city_reference"
        and reference["eta_minutes"] > 30
    )
    response = await client.post(
        "/api/addresses",
        json={
            "label": "Home",
            "details": "Test",
            "city": "Mumbai",
            "latitude": 19,
            "longitude": 73,
        },
    )
    assert response.status_code == 201
    assert (await get(client, path))["location_source"] == "address"
    direct = await get(client, path, latitude=19.01, longitude=73)
    assert direct["location_source"] == "coordinates" and direct["eta_minutes"] == 33
    assert not direct["location_estimated"]
    assert (await client.get(path, params={"city": "Pune"})).status_code == 404
    assert (
        await client.get(f"{ROOT}/{rid}/menu", params={"city": "Pune"})
    ).status_code == 404
    pune = (await get(client, city="Pune"))["items"]
    assert len(pune) == 1 and pune[0]["location_source"] == "catalogue_center"
    assert not (await get(client, city="No such city"))["items"]
    await sign_in(client)
    assert (await client.patch("/api/profile", json={"city": None})).status_code == 200
    unknown = await get(client, path)
    assert unknown["eta_minutes"] is None and unknown["location_source"] == "unknown"
    unknown_eta = await client.get(path, params={"max_eta_minutes": 60})
    assert unknown_eta.status_code == 409
    assert unknown_eta.json()["error"]["code"] == "ETA_UNKNOWN"


async def test_sort_pages_and_availability(catalogue):
    client, rid, _, _ = catalogue
    assert {r["name"] for r in (await get(client, available=False))["items"]} == {
        "Night",
        "Closed",
    }
    for sort in (
        "recommended",
        "price_asc",
        "price_desc",
        "rating",
        "fastest",
        "distance",
    ):
        first = await get(client, page_size=1, sort=sort)
        assert first == await get(client, page_size=1, sort=sort)
        second = await get(client, page=2, page_size=1, sort=sort)
        assert first["total_pages"] == second["total"] == 2
        assert first["items"][0]["restaurant_id"] != second["items"][0]["restaurant_id"]
        if sort.startswith("price"):
            assert first["items"][0]["name"] == (
                "Split Kitchen" if sort == "price_asc" else "Masala House"
            )
    menu = await get(client, f"{ROOT}/{rid}/menu", sort="fastest")
    assert [d["eta_minutes"] for d in menu["items"]] == [10, 30, 31]
    last = await get(client, page=10)
    assert last["total"] == 2 and not last["items"] and not last["suggestions"]


async def test_authorization_and_validation(catalogue):
    client, rid, did, _ = catalogue
    for params in [
        {"page": 0},
        {"page_size": 51},
        {"latitude": 10},
        {"min_price": 3, "max_price": 2},
        {"vegetarian": True, "egg": True},
        {"user_id": str(uuid4())},
    ]:
        assert (await client.get(ROOT, params=params)).status_code == 422
    client.headers.clear()
    for path in [ROOT, f"{ROOT}/{rid}", f"{ROOT}/{rid}/menu", f"/api/dishes/{did}"]:
        assert (await client.get(path)).status_code == 401
