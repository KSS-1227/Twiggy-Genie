from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response
from sqlalchemy import select, update

from app.core.money import to_paise, to_rupees
from app.core.normalization import key
from app.models import Address, Profile, User
from app.schemas.identity import AddressPatch, AddressResult, NewAddress, ProfileFields
from app.services.identity import DB, Current

router = APIRouter(prefix="/api", tags=["Account"])


def profile_fields(profile: Profile) -> ProfileFields:
    amount = profile.default_budget_paise
    return ProfileFields(
        display_name=profile.display_name,
        city=profile.city,
        diet=profile.diet,
        allergens=profile.allergens,
        default_budget=None if amount is None else to_rupees(amount),
    )


@router.get("/profile")
async def profile(user: Current, db: DB) -> ProfileFields:
    row = await db.scalar(select(Profile).where(Profile.user_id == user.user_id))
    if not row:
        raise HTTPException(404)
    return profile_fields(row)


@router.patch("/profile")
async def patch_profile(payload: ProfileFields, user: Current, db: DB) -> ProfileFields:
    row = await db.scalar(
        select(Profile).where(Profile.user_id == user.user_id).with_for_update()
    )
    if not row:
        raise HTTPException(404)
    changes = payload.model_dump(exclude_unset=True)
    if "default_budget" in changes:
        amount = changes.pop("default_budget")
        row.default_budget_paise = to_paise(amount) if amount is not None else None
    for field, value in changes.items():
        setattr(row, field, value)
    result = profile_fields(row)
    await db.commit()
    return result


def owned(uid: UUID):
    return (
        select(Address)
        .where(Address.user_id == uid)
        .order_by(Address.is_default.desc(), Address.created_at, Address.id)
    )


async def lock_owner(db: DB, uid: UUID):
    # Serializes even the first two concurrent inserts for an empty address book.
    if not await db.scalar(
        select(User.id).where(User.id == uid, User.active).with_for_update()
    ):
        raise HTTPException(403)


async def clear_default(db: DB, uid: UUID):
    await db.execute(
        update(Address)
        .where(Address.user_id == uid, Address.is_default)
        .values(is_default=False)
    )


async def address_for_update(db: DB, uid: UUID, address_id: UUID):
    await lock_owner(db, uid)
    row = await db.scalar(owned(uid).where(Address.id == address_id))
    if row is None:
        raise HTTPException(404)
    return row


@router.get("/addresses")
async def addresses(user: Current, db: DB) -> list[AddressResult]:
    return [
        AddressResult.model_validate(row)
        for row in await db.scalars(owned(user.user_id))
    ]


@router.get("/addresses/approximate-location")
async def approximate_location(
    request: Request,
    user: Current,
    city: str = Query(min_length=1, max_length=120),
):
    references = request.app.state.settings.city_references
    for reference_city, point in references.items():
        if key(reference_city) == key(city):
            return {
                "city": reference_city,
                "latitude": point[0],
                "longitude": point[1],
                "approximate": True,
            }
    raise HTTPException(404, detail="Approximate city location is unavailable.")


@router.post("/addresses", status_code=201)
async def create_address(payload: NewAddress, user: Current, db: DB) -> AddressResult:
    await lock_owner(db, user.user_id)
    row = Address(user_id=user.user_id, **payload.model_dump())
    if row.is_default:
        await clear_default(db, user.user_id)
    elif not await db.scalar(owned(user.user_id).limit(1)):
        row.is_default = True
    db.add(row)
    await db.commit()
    return AddressResult.model_validate(row)


@router.patch("/addresses/{address_id}")
async def change_address(
    address_id: UUID, payload: AddressPatch, user: Current, db: DB
) -> AddressResult:
    row = await address_for_update(db, user.user_id, address_id)
    if payload.is_default and not row.is_default:
        await clear_default(db, user.user_id)
    if payload.is_default is False and row.is_default:
        raise HTTPException(409)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(row, field, value)
    await db.commit()
    return AddressResult.model_validate(row)


@router.delete("/addresses/{address_id}", status_code=204)
async def delete_address(address_id: UUID, user: Current, db: DB):
    row = await address_for_update(db, user.user_id, address_id)
    await db.delete(row)
    if row.is_default:
        await db.flush()
        next_address = await db.scalar(owned(user.user_id).limit(1))
        if next_address:
            next_address.is_default = True
    await db.commit()
    return Response(status_code=204)
