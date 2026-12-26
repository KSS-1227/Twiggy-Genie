import math
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta, timezone
from statistics import mean

from app.core.normalization import key
from app.schemas.catalogue import Source

IST = timezone(timedelta(hours=5, minutes=30))
type Point = tuple[float, float]


def delivery_city(profile_city, address_city=None, requested_city=None):
    """Resolve the city used for delivery estimates consistently across flows."""
    for city in (requested_city, address_city, profile_city):
        if city and key(city):
            return key(city)
    return None


def clock() -> datetime:
    return datetime.now(UTC)


def haversine(start: Point, end: Point) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*start, *end))
    a = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * 6371 * math.asin(math.sqrt(min(1, max(0, a))))


def travel_minutes(distance_km: float, speed_kmph: float) -> int:
    return math.ceil(distance_km / speed_kmph * 60)


def is_open(
    available: bool, hours: dict | None, now: datetime, *, ignore_hours: bool = False
) -> bool:
    if not available or not hours:
        return available
    try:
        start = time.fromisoformat(hours["open"])
        end = time.fromisoformat(hours["close"])
    except (KeyError, TypeError, ValueError):
        return False
    if start.tzinfo or end.tzinfo or start == end:
        return False
    if ignore_hours:
        return True
    current = now.astimezone(IST).time()
    if start < end:
        return start <= current < end
    return current >= start or current < end


@dataclass(frozen=True)
class Location:
    point: Point | None
    source: Source

    @property
    def estimated(self):
        return self.source in ("city_reference", "catalogue_center")


def locate(query, city, address, references, restaurants) -> Location:
    if query.latitude is not None:
        return Location((float(query.latitude), float(query.longitude)), "coordinates")
    if not city:
        return Location(None, "unknown")
    if address and key(address.city) == city:
        point = (float(address.latitude), float(address.longitude))
        for reference_city, reference_point in references.items():
            if key(reference_city) == city and all(
                math.isclose(actual, reference, rel_tol=0, abs_tol=1e-7)
                for actual, reference in zip(point, reference_point, strict=True)
            ):
                return Location(point, "city_reference")
        return Location(point, "address")
    for name, point in references.items():
        if key(name) == city:
            return Location(point, "city_reference")
    points = [
        (float(r.latitude), float(r.longitude))
        for r in restaurants
        if key(r.city) == city
    ]
    if points:
        return Location(
            (mean(p[0] for p in points), mean(p[1] for p in points)), "catalogue_center"
        )
    return Location(None, "unknown")
