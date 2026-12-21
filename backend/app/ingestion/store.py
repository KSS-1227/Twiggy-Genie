from datetime import UTC, datetime

from sqlalchemy import select, text
from sqlalchemy import update as sql_update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Dish, Restaurant

from .records import Dataset, key


def update(entity, values, summary):
    if any(getattr(entity, k) != v for k, v in values.items()):
        for k, v in values.items():
            setattr(entity, k, v)
        summary["updated"] += 1
    else:
        summary["unchanged"] += 1


async def persist(session: AsyncSession, data: Dataset, replace=False):
    # Serialize catalogue writers even when no rows exist yet.
    await session.execute(
        text("LOCK TABLE twiggy.restaurants, twiggy.dishes IN SHARE ROW EXCLUSIVE MODE")
    )
    summary = {
        "source": data.source,
        "restaurants": len(data.restaurants),
        "dishes": len(data.dishes),
        "inserted": 0,
        "updated": 0,
        "unchanged": 0,
        "retired": 0,
    }
    restaurants = {}
    retired_ids = []
    for r in await session.scalars(select(Restaurant)):
        if r.source != data.source:
            if r.retired_at is None:
                if not replace or r.source != "synthetic" or data.source != "official":
                    raise ValueError(
                        "Different active source. Use a separate database or explicit synthetic replacement"
                    )
                r.retired_at = datetime.now(UTC)
                r.available = False
                retired_ids.append(r.id)
                summary["retired"] += 1
            continue
        if r.retired_at is not None:
            raise ValueError("Cannot silently reactivate retired data")
        restaurants[key(r.external_id)] = r
    if retired_ids:
        await session.execute(
            sql_update(Dish)
            .where(Dish.restaurant_id.in_(retired_ids))
            .values(available=False)
        )
    for record in data.restaurants:
        code = key(record.external_id)
        if code in restaurants:
            update(
                restaurants[code],
                record.model_dump(exclude={"external_id", "source"}),
                summary,
            )
        else:
            restaurants[code] = Restaurant(**record.model_dump())
            session.add(restaurants[code])
            summary["inserted"] += 1
    await session.flush()
    existing = {
        (d.restaurant_id, key(d.external_id)): d
        for d in await session.scalars(
            select(Dish).join(Restaurant).where(Restaurant.source == data.source)
        )
    }
    for dish in data.dishes:
        parent = restaurants[key(dish.restaurant_external_id)].id
        old = existing.get((parent, key(dish.external_id)))
        values = dish.model_dump(
            exclude={"restaurant_external_id", "source", "external_id"}
        )
        if old:
            update(old, values, summary)
        else:
            session.add(
                Dish(**values, restaurant_id=parent, external_id=dish.external_id)
            )
            summary["inserted"] += 1
    await session.flush()
    return summary


async def ingest(session: AsyncSession, data: Dataset, *, dry_run=False, replace=False):
    async with session.begin():
        report = await persist(session, data, replace)
        if dry_run:
            await session.rollback()
        return {**report, "dry_run": dry_run}


async def stats(session: AsyncSession):
    row = await session.execute(
        text("""
    SELECT count(DISTINCT r.id) AS restaurants, count(d.id) AS dishes,
           count(DISTINCT lower(r.city)) AS cities, count(DISTINCT r.source) AS sources,
           min(r.source) AS source,
           count(*) FILTER (WHERE r.id IS NULL) AS orphans,
           count(*) FILTER (WHERE d.id IS NOT NULL AND d.allergens IS NULL) AS unknown_allergens,
           count(*) FILTER (WHERE d.jain AND d.diet IS DISTINCT FROM 'veg') AS invalid_jain
    FROM twiggy.restaurants r FULL JOIN twiggy.dishes d ON d.restaurant_id=r.id
    WHERE r.retired_at IS NULL
    """)
    )
    return dict(row.mappings().one())


async def verify(session: AsyncSession):
    report = await stats(session)
    if (
        report["sources"] != 1
        or report["orphans"]
        or report["invalid_jain"]
        or not report["dishes"]
    ):
        raise ValueError(f"Catalogue integrity failed: {report}")
    if report["source"] == "synthetic":
        uneven = await session.scalar(
            text("""SELECT count(*) FROM (
          SELECT r.id FROM twiggy.restaurants r LEFT JOIN twiggy.dishes d ON d.restaurant_id=r.id
          WHERE r.retired_at IS NULL GROUP BY r.id HAVING count(d.id) <> 25
        ) invalid""")
        )
        if uneven or (report["restaurants"], report["dishes"], report["cities"]) != (
            120,
            3000,
            6,
        ):
            raise ValueError(f"Synthetic counts failed: {report}")
    return report
