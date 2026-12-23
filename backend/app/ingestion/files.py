import csv
import json
from decimal import Decimal
from pathlib import Path

from app.core.money import to_paise

from .records import Dataset, DishRecord, Intent, RestaurantRecord, key


def unique_object(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError(f"Duplicate JSON field {name}")
        result[name] = value
    return result


def rows(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        if path.suffix == ".json":
            data = json.load(f, parse_float=Decimal, object_pairs_hook=unique_object)
            if not isinstance(data, list):
                raise ValueError(f"{path.name} requires an array")
            yield from data
        elif path.suffix == ".csv":
            reader = csv.DictReader(f, strict=True)
            fields = reader.fieldnames
            if not fields or len(fields) != len(set(fields)):
                raise ValueError(f"{path.name} missing or duplicate headers")
            for row in reader:
                if None in row or None in row.values():
                    raise ValueError(f"{path.name} malformed row {reader.line_num}")
                yield {k: v if v.strip() else None for k, v in row.items()}
        else:
            raise ValueError("Use JSON or CSV")


def map_row(row, model, is_csv):
    if not isinstance(row, dict):
        raise TypeError("Expected object")
    data = dict(row)
    if "id" in data and "external_id" not in data:
        common = {"external_id": data.pop("id"), "source": "official"}
        if model is Intent:
            return model.model_validate({**data, **common})
        if model is RestaurantRecord:
            start, end = data.pop("open_hours").split("-")
            return model.model_validate(
                {
                    **common,
                    "name": data["name"],
                    "city": data["city"],
                    "description": data["description"],
                    "rating": data["rating"],
                    "latitude": data["lat"],
                    "longitude": data["lng"],
                    "available": data["is_open"],
                    "cuisines": [data["cuisine"]],
                    "hours": {"open": start, "close": end},
                }
            )
        allergens = data.get("allergens")
        if is_csv and "allergens" in data:
            allergens = allergens.split(";") if allergens else []
        return model.model_validate(
            {
                **common,
                "restaurant_external_id": data["restaurant_id"],
                "name": data["name"],
                "rating": data["rating"],
                "price_paise": to_paise(data["price"]),
                "category": "Unspecified",
                "prep_minutes": int(data["prep_minutes"]),
                "available": True,
                "allergens": allergens,
                "diet": data["veg_type"],
                "jain": data["jain_friendly"],
                "spice": {
                    0: "mild",
                    1: "mild",
                    2: "mild",
                    3: "medium",
                    4: "spicy",
                    5: "spicy",
                }[int(data["spice_level"])],
            }
        )
    if is_csv:
        for name in ("allergens", "cuisines", "hours"):
            if data.get(name) is not None:
                data[name] = json.loads(data[name], object_pairs_hook=unique_object)
        for name in ("price_paise", "prep_minutes"):
            if name in data:
                raw = data[name]
                if not raw or not raw.strip().isdecimal():
                    raise ValueError(f"Expected integer {name}")
                data[name] = int(raw)
    if model is DishRecord and "price_inr" in data:
        if "price_paise" in data:
            raise ValueError("Conflicting price units")
        data["price_paise"] = to_paise(data.pop("price_inr"))
    return model.model_validate(data)


def records(path, model):
    result = []
    for n, row in enumerate(rows(path), 1):
        try:
            result.append(map_row(row, model, path.suffix == ".csv"))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{path.name} record {n}: {exc}") from exc
    return result


def load(folder: Path, fmt: str) -> Dataset:
    return Dataset(
        restaurants=records(folder / f"restaurants.{fmt}", RestaurantRecord),
        dishes=records(folder / f"dishes.{fmt}", DishRecord),
    )


def intents(path: Path) -> list[Intent]:
    items = records(path, Intent)
    if (
        len({key(i.external_id) for i in items}) != len(items)
        or len({i.source for i in items}) != 1
    ):
        raise ValueError("Expected unique intents from one source")
    return items


def write(folder: Path, fmt: str, data: Dataset):
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("restaurants", "dishes"):
        items = [r.model_dump(mode="json") for r in getattr(data, name)]
        path = folder / f"{name}.{fmt}"
        with path.open("x", encoding="utf-8", newline="") as f:
            if fmt == "json":
                json.dump(items, f, ensure_ascii=False, indent=2)
            else:
                writer = csv.DictWriter(f, fieldnames=items[0].keys())
                writer.writeheader()
                for item in items:
                    writer.writerow(
                        {
                            k: json.dumps(v) if isinstance(v, (list, dict)) else v
                            for k, v in item.items()
                        }
                    )
