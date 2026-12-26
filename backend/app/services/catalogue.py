import re
from datetime import datetime
from math import ceil
from uuid import UUID

import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.money import to_paise, to_rupees
from app.models import Address, Cart, Profile
from app.models import Dish as D
from app.models import Restaurant as R
from app.schemas.catalogue import (
    DishResult,
    MatchDetails,
    RestaurantResult,
    Results,
    Search,
)
from app.schemas.identity import Principal
from app.services.cart_rules import CartError, Limits
from app.services.delivery import (
    delivery_city,
    haversine,
    is_open,
    locate,
    travel_minutes,
)
from app.services.policy import FoodPolicy, Spending


def contains(field, term):
    return sa.func.lower(field).contains(term, autoescape=True)


def dish_name_match(term):
    phrase = contains(D.name, term)
    words = set(re.findall(r"[^\W_]+", term))
    if len(words) < 2:
        return phrase
    return sa.or_(
        phrase,
        sa.and_(*(D.name.op("~*")(rf"\m{word}\M") for word in sorted(words))),
    )


def cuisine_match(term):
    # Dish cuisine is authoritative. Restaurant tags fill only missing classifications.
    return sa.or_(
        contains(D.cuisine, term),
        sa.and_(
            D.cuisine.is_(None),
            contains(sa.func.array_to_string(R.cuisines, "|"), term),
        ),
    )


def ranking(q, eta, limit):
    f = sa.func
    relevance = sa.literal(0)
    if q.q:
        relevance = sa.case(
            (sa.or_(f.lower(D.name) == q.q, f.lower(R.name) == q.q), 1),
            (contains(D.name, q.q), 0.9),
            (contains(R.name, q.q), 0.8),
            else_=0.65,
        )
    ratings = f.coalesce(R.rating, 0) * 0.05 + f.coalesce(D.rating, 0) * 0.03
    speed = f.coalesce(1.0 / (1.0 + eta / 30.0), 0)
    # Decimal money is converted to a dimensionless score only after filtering.
    value = (
        1 - sa.cast(D.price_paise, sa.Numeric) / max(1, limit)
        if limit is not None
        else 1 / (1 + sa.cast(D.price_paise, sa.Numeric) / 30000)
    )
    spice = (
        sa.case((D.spice == (q.preferred_spice or q.spice), 1), else_=0)
        if q.preferred_spice or q.spice
        else 0
    )
    return relevance * 0.25 + ratings + speed * 0.15 + value * 0.12 + spice * 0.08


def ordering(q, c, menu):
    primary = {
        "recommended": c.score.desc(),
        "price_asc": c.price_paise.asc(),
        "price_desc": c.price_paise.desc(),
        "rating": (c.dish_rating if menu else c.restaurant_rating).desc().nulls_last(),
        "distance": c.distance.asc().nulls_last(),
        "fastest": c.eta.asc().nulls_last(),
    }
    return [
        primary[q.sort],
        *([] if q.sort == "recommended" else [c.score.desc()]),
        c.restaurant_id,
        c.dish_id,
    ]


async def context(db, uid, q, settings, now, rid):
    profile = await db.scalar(sa.select(Profile).where(Profile.user_id == uid))
    if not profile:
        raise HTTPException(404)
    address = await db.scalar(
        sa.select(Address).where(Address.user_id == uid, Address.is_default)
    )
    city = delivery_city(profile.city, address.city if address else None, q.city)
    # Read only location and hours for the chosen city. Its centroid must not
    # depend on which dishes, hours or restaurants match the search.
    stmt = sa.select(R.id, R.city, R.latitude, R.longitude, R.available, R.hours).where(
        R.retired_at.is_(None)
    )
    if city:
        stmt = stmt.where(
            sa.func.lower(
                sa.func.regexp_replace(sa.func.trim(R.city), r"\s+", " ", "g")
            )
            == city
        )
    elif rid:
        stmt = stmt.where(R.id == rid)
    rows = (await db.execute(stmt)).all()
    location = locate(q, city, address, settings.city_references, rows)
    if rid and not any(r.id == rid for r in rows):
        raise HTTPException(404)
    trips = []
    for r in rows:
        if rid and r.id != rid:
            continue
        opened = is_open(r.available, r.hours, now, ignore_hours=settings.ignore_opening_hours)
        if q.available is not None and opened != q.available:
            continue
        distance = travel = None
        if location.point:
            distance = haversine(
                location.point, (float(r.latitude), float(r.longitude))
            )
            travel = travel_minutes(distance, settings.delivery_speed_kmph)
        trips.append((r.id, opened, distance, travel))
    return profile, location, trips


def candidates(q, policy, spending, trips, did):
    # Typed arrays keep the SQL shape fixed and retain numeric types even
    # when every distance and travel time is unknown.
    ids, opened, distances, minutes = zip(*trips, strict=True)
    trip = (
        sa.func.unnest(
            sa.bindparam("trip_ids", ids, type_=sa.ARRAY(sa.Uuid)),
            sa.bindparam("opened", opened, type_=sa.ARRAY(sa.Boolean)),
            sa.bindparam("distances", distances, type_=sa.ARRAY(sa.Float)),
            sa.bindparam("minutes", minutes, type_=sa.ARRAY(sa.Integer)),
        )
        .table_valued(
            sa.column("rid", sa.Uuid),
            sa.column("opened", sa.Boolean),
            sa.column("distance", sa.Float),
            sa.column("travel", sa.Integer),
        )
        .render_derived(name="trip")
    )
    eta = D.prep_minutes + trip.c.travel
    stmt = (
        sa.select(
            R.id.label("restaurant_id"),
            R.external_id.label("restaurant_external_id"),
            R.name.label("restaurant_name"),
            R.city,
            R.cuisines,
            R.rating.label("restaurant_rating"),
            trip.c.opened,
            trip.c.distance,
            trip.c.travel,
            D.id.label("dish_id"),
            D.external_id.label("dish_external_id"),
            D.name.label("dish_name"),
            D.category,
            D.cuisine,
            D.diet,
            D.jain,
            D.spice,
            D.allergens,
            D.price_paise,
            D.rating.label("dish_rating"),
            D.prep_minutes,
            eta.label("eta"),
            ranking(q, eta, spending.limit).label("score"),
        )
        .select_from(D)
        .join(R, R.id == D.restaurant_id)
        .join(trip, trip.c.rid == R.id)
        .where(policy.eligible(), R.retired_at.is_(None))
    )
    if did:
        stmt = stmt.where(D.id == did)
    if q.q:
        stmt = stmt.where(
            sa.or_(contains(R.name, q.q), dish_name_match(q.q), cuisine_match(q.q))
        )
    if q.restaurant_name:
        stmt = stmt.where(contains(R.name, q.restaurant_name))
    if q.dish_name:
        stmt = stmt.where(dish_name_match(q.dish_name))
    if q.min_rating is not None:
        stmt = stmt.where(R.rating >= q.min_rating)
    if q.min_price is not None:
        stmt = stmt.where(D.price_paise >= to_paise(q.min_price))
    if q.jain is False:
        stmt = stmt.where(D.jain.is_(False))
    filters = {}
    if spending.limit is not None:
        filters["increase_budget"] = D.price_paise <= spending.limit
    if q.max_eta_minutes is not None:
        filters["increase_eta"] = eta <= q.max_eta_minutes
    if q.cuisine:
        filters["change_cuisine"] = cuisine_match(q.cuisine)
    if q.spice:
        filters["change_spice"] = D.spice == q.spice
    return stmt, filters


async def alternatives(db, stmt, filters):
    if not filters:
        return []
    # Probe one change at a time with every safety and other filter intact.
    probes = []
    for name in filters:
        probe = stmt.where(*(expr for key, expr in filters.items() if key != name))
        if name == "increase_eta":
            probe = probe.where(
                stmt.selected_columns.eta.is_not(None),
                stmt.selected_columns.eta <= 1440,
            )
        if name == "change_spice":
            probe = probe.where(D.spice.is_not(None))
        probes.append(probe.exists().label(name))
    row = (await db.execute(sa.select(*probes))).mappings().one()
    return [name for name in filters if row[name]]


def page_query(stmt, q, menu, offset=None):
    matches = stmt.cte("matches")
    if not menu:
        c = matches.c
        matches = sa.select(
            matches,
            sa.func.row_number()
            .over(partition_by=c.restaurant_id, order_by=ordering(q, c, False))
            .label("position"),
            sa.func.count().over(partition_by=c.restaurant_id).label("matched"),
            sa.func.min(c.eta).over(partition_by=c.restaurant_id).label("earliest"),
        ).cte("ranked")
    result = sa.select(matches, sa.func.count().over().label("total"))
    if not menu:
        result = result.where(matches.c.position == 1)
    return (
        result.order_by(*ordering(q, matches.c, menu))
        .limit(q.page_size)
        .offset(offset if offset is not None else (q.page - 1) * q.page_size)
    )


def present(row, location, q, limit, menu):
    geo = {
        "location_source": location.source,
        "location_estimated": location.estimated,
        "distance_km": round(row.distance, 4) if row.distance is not None else None,
    }
    details = MatchDetails(
        diet_compatible=True,
        allergen_conflict=False,
        within_budget=None if limit is None else row.price_paise <= limit,
        budget_remaining=None if limit is None else to_rupees(limit - row.price_paise),
        within_eta=None if q.max_eta_minutes is None else row.eta <= q.max_eta_minutes,
        minutes_saved=None
        if q.max_eta_minutes is None
        else q.max_eta_minutes - row.eta,
    )
    dish = DishResult(
        dish_external_id=row.dish_external_id,
        restaurant_external_id=row.restaurant_external_id,
        dish_id=row.dish_id,
        restaurant_id=row.restaurant_id,
        restaurant_name=row.restaurant_name,
        restaurant_open=row.opened,
        dish_name=row.dish_name,
        category=row.category,
        cuisine=row.cuisine,
        diet=row.diet,
        jain=row.jain,
        spice=row.spice,
        allergens=row.allergens,
        price=to_rupees(row.price_paise),
        rating=row.dish_rating,
        prep_minutes=row.prep_minutes,
        travel_minutes=row.travel,
        eta_minutes=row.eta,
        match_details=details,
        **geo,
    )
    if menu:
        return dish
    return RestaurantResult(
        restaurant_external_id=row.restaurant_external_id,
        restaurant_id=row.restaurant_id,
        name=row.restaurant_name,
        city=row.city,
        cuisines=row.cuisines,
        rating=row.restaurant_rating,
        available=row.opened,
        eta_minutes=row.earliest,
        matching_dish_count=row.matched,
        recommended_dish=dish,
        **geo,
    )


async def search(
    db: AsyncSession,
    user: Principal,
    q: Search,
    settings: Settings,
    now: datetime,
    *,
    restaurant_id: UUID | None = None,
    dish_id: UUID | None = None,
    menu: bool = False,
    offset: int | None = None,
    respect_cart_limit: bool = False,
):
    cart = (
        await db.execute(
            sa.select(Cart.max_eta_minutes, Cart.deliver_by).where(
                Cart.user_id == user.user_id, Cart.status == "active"
            )
        )
    ).one_or_none()
    if cart:
        # Explicit search filters can explore alternatives before approval.
        # The absolute deadline still applies to any relative estimate.
        minutes = q.max_eta_minutes
        if cart.max_eta_minutes is not None and (respect_cart_limit or minutes is None):
            minutes = min(minutes or cart.max_eta_minutes, cart.max_eta_minutes)
        q = q.model_copy(
            update={
                "max_eta_minutes": Limits(None, minutes, cart.deliver_by).eta_limit(now)
            }
        )
    profile, location, trips = await context(
        db, user.user_id, q, settings, now, restaurant_id
    )
    if q.max_eta_minutes is not None and location.point is None:
        raise CartError("ETA_UNKNOWN", location_source=location.source)
    spending = Spending.resolve(profile, q)
    policy = FoodPolicy.resolve(profile, q)
    items = []
    suggestions = []
    total = 0
    if trips and policy.categories:
        base, filters = candidates(q, policy, spending, trips, dish_id)
        stmt = base.where(*filters.values())
        rows = (await db.execute(page_query(stmt, q, menu, offset))).all()
        if not rows and (q.page > 1 or offset):
            first = (
                await db.execute(
                    page_query(stmt, q.model_copy(update={"page": 1}), menu)
                )
            ).first()
            total = first.total if first else 0
        if rows:
            total = rows[0].total
            items = [present(r, location, q, spending.limit, menu) for r in rows]
        elif not total and not dish_id:
            suggestions = await alternatives(db, base, filters)
    page_type = Results[DishResult] if menu else Results[RestaurantResult]
    return page_type(
        items=items,
        total=total,
        page=q.page,
        page_size=q.page_size,
        total_pages=ceil(total / q.page_size),
        budget_source=spending.source,
        budget=to_rupees(spending.limit) if spending.limit is not None else None,
        suggestions=suggestions,
    )
