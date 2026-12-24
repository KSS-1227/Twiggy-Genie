import json
import secrets
import time
from decimal import Decimal
from uuid import uuid4

import httpx
import jwt
import pytest
import sqlalchemy as sa
from cryptography.hazmat.primitives.asymmetric import ec
from supabase_auth import AsyncGoTrueClient

from app.main import logger
from app.models import Profile, User
from app.services import identity

BASE = "https://project.example"
EVAL = {"diet": "veg", "city": "Mumbai", "allergens": ["peanuts"], "budget": 500}
ADDRESS = {
    "label": "Home",
    "details": "Flat 3",
    "city": "Mumbai",
    "latitude": 19.11,
    "longitude": 72.85,
}


def auth(token):
    return {"Authorization": "Bearer " + token}


async def issue(client, **values):
    response = await client.post("/api/eval/token", json=EVAL | values)
    assert response.status_code == 200
    assert set(response.json()) == {"token"}
    assert response.headers["cache-control"] == "no-store"
    return response.json()["token"]


@pytest.mark.parametrize("diet", ["veg", "jain", "eggetarian", "nonveg"])
async def test_eval_contract(api, db, diet):
    client, _ = api
    first = await issue(client, diet=diet)
    second = await issue(client, diet=diet)
    assert first != second
    owners = set()
    for token in [first, second]:
        me = (await client.get("/api/auth/me", headers=auth(token))).json()
        assert me["user_type"] == "evaluation"
        owners.add(me["user_id"])
        row = await db.scalar(
            sa.select(User).where(User.eval_digest == identity.digest(token))
        )
        assert row.supabase_id is None and str(row.id) == me["user_id"]
        profile = await db.scalar(sa.select(Profile).where(Profile.user_id == row.id))
        assert profile.default_budget_paise == 50000 and profile.diet == diet
        assert profile.city == "Mumbai" and profile.allergens == ["peanuts"]
    assert len(owners) == 2


async def test_access_denied(api, db):
    client, settings = api
    for headers in (
        {},
        auth("malformed"),
        auth("ev_bad"),
        auth("ev_" + "a" * 43),
        auth("a.b.c"),
    ):
        r = await client.get("/api/profile", headers=headers)
        assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"
    token = await issue(client)
    assert (
        await client.post("/api/auth/logout", headers=auth(token))
    ).status_code == 403
    stmt = sa.update(User).where(User.eval_digest == identity.digest(token))
    await db.execute(stmt.values(active=False))
    await db.commit()
    assert (await client.get("/api/profile", headers=auth(token))).status_code == 403
    await db.execute(stmt.values(active=True, eval_expires_at=sa.func.now()))
    await db.commit()
    assert (await client.get("/api/profile", headers=auth(token))).status_code == 401
    settings.eval_enabled = False
    assert (await client.post("/api/eval/token", json=EVAL)).status_code == 404


async def test_limit_and_validation(api):
    client, settings = api
    settings.eval_requests_per_minute = 1
    for extra in (
        {"user_id": str(uuid4())},
        {"diet": "egg"},
        {"budget": 0.001},
        {"budget": True},
        {"allergens": None},
    ):
        assert (
            await client.post("/api/eval/token", json=EVAL | extra)
        ).status_code == 422
    await issue(client)
    response = await client.post("/api/eval/token", json=EVAL)
    assert response.status_code == 429 and "retry-after" in response.headers


async def test_profile_isolation(api):
    client, _ = api
    owner = auth(await issue(client, city="Kochi", budget=199.99))
    other = auth(await issue(client))
    update = {
        "display_name": "  Tara ",
        "allergens": [" PeAnUt ", "PEANUTS", "  Pink   Pepper  "],
    }
    r = await client.patch("/api/profile", headers=owner, json=update)
    assert r.status_code == 200
    assert r.json() == {
        "display_name": "Tara",
        "city": "Kochi",
        "diet": "veg",
        "allergens": ["peanuts", "pink pepper"],
        "default_budget": "199.99",
    }
    assert (await client.get("/api/profile", headers=owner)).json() == r.json()
    assert (await client.get("/api/profile", headers=other)).json()["city"] == "Mumbai"
    assert (
        await client.patch(
            "/api/profile", headers=owner, json={"user_id": str(uuid4())}
        )
    ).status_code == 422
    result = await client.patch(
        "/api/profile", headers=owner, json={"default_budget": 25.05}
    )
    assert Decimal(result.json()["default_budget"]) == Decimal("25.05")


async def test_addresses(api):
    client, settings = api
    h = auth(await issue(client))
    settings.city_references = {"Mumbai": (19.076, 72.8777)}
    approximate = await client.get(
        "/api/addresses/approximate-location",
        headers=h,
        params={"city": "mumbai"},
    )
    assert approximate.status_code == 200
    assert approximate.json() == {
        "city": "Mumbai",
        "latitude": 19.076,
        "longitude": 72.8777,
        "approximate": True,
    }
    assert (
        await client.get(
            "/api/addresses/approximate-location",
            headers=h,
            params={"city": "Unknown City"},
        )
    ).status_code == 404
    other = auth(await issue(client))
    path = "/api/addresses"
    for bad in ({"latitude": 100}, {"user_id": str(uuid4())}, {"is_default": "yes"}):
        assert (
            await client.post(path, headers=h, json=ADDRESS | bad)
        ).status_code == 422
    first = await client.post(path, headers=h, json=ADDRESS)
    assert first.status_code == 201 and first.json()["is_default"]
    second = await client.post(
        path, headers=h, json=ADDRESS | {"label": "Office", "is_default": True}
    )
    assert second.status_code == 201
    assert (await client.get(path, headers=other)).json() == []
    item = path + "/" + first.json()["id"]
    assert (
        await client.patch(item, headers=other, json={"label": "Changed"})
    ).status_code == 404
    assert (await client.delete(item, headers=other)).status_code == 404
    rows = (await client.get(path, headers=h)).json()
    assert [(r["label"], r["is_default"]) for r in rows] == [
        ("Office", True),
        ("Home", False),
    ]
    patched = await client.patch(
        item, headers=h, json={"is_default": True, "label": "House"}
    )
    assert patched.json()["label"] == "House"
    assert (
        await client.patch(item, headers=h, json={"is_default": False})
    ).status_code == 409
    assert (await client.delete(item, headers=h)).status_code == 204
    assert (await client.get(path, headers=h)).json() == [second.json()]


async def test_issuance_rollback(api, db):
    client, _ = api
    await db.execute(
        sa.text(
            "ALTER TABLE twiggy.profiles ADD CONSTRAINT simulate_failure CHECK (city <> 'Fail')"
        )
    )
    await db.commit()
    count = sa.select(sa.func.count()).select_from(User)
    before = await db.scalar(count)
    await db.commit()
    result = await client.post("/api/eval/token", json=EVAL | {"city": "Fail"})
    assert result.status_code == 500 and "simulate_failure" not in result.text
    assert await db.scalar(count) == before


class AuthServer:
    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.subject = str(uuid4())
        self.sid = str(uuid4())
        self.password = secrets.token_urlsafe(16)
        self.refresh = secrets.token_urlsafe(32)
        self.confirmed = True
        self.calls = []

    def token(self, **claims):
        body = {
            "sub": self.subject,
            "session_id": self.sid,
            "role": "authenticated",
            "iss": BASE + "/auth/v1",
            "aud": "authenticated",
            "exp": int(time.time()) + 300,
            "iat": int(time.time()),
            "email": "dev@example.com",
            "phone": "",
            "aal": "aal1",
            "is_anonymous": False,
        }
        return jwt.encode(
            body | claims, self.key, algorithm="ES256", headers={"kid": "test"}
        )

    def respond(self, request):
        endpoint = request.url.path.split("/")[-1]
        self.calls.append(endpoint)
        user = {
            "id": self.subject,
            "email": "dev@example.com",
            "aud": "authenticated",
            "app_metadata": {},
            "user_metadata": {},
            "created_at": "2025-01-01T00:00:00Z",
        }
        if endpoint == "signup":
            return httpx.Response(200, json=user)
        if endpoint == "jwks.json":
            public = json.loads(
                jwt.algorithms.ECAlgorithm.to_jwk(self.key.public_key())
            )
            return httpx.Response(
                200,
                json={
                    "keys": [
                        public
                        | {
                            "alg": "ES256",
                            "kid": "test",
                            "use": "sig",
                            "key_ops": ["verify"],
                        }
                    ]
                },
            )
        if endpoint == "logout":
            assert request.url.params["scope"] == "local"
            return httpx.Response(204)
        if self.confirmed:
            user["email_confirmed_at"] = user["created_at"]
        if endpoint == "user":
            return httpx.Response(200, json=user)
        assert endpoint == "token"
        data = json.loads(request.content)
        if (
            data.get("password") != self.password
            and data.get("refresh_token") != self.refresh
        ):
            return httpx.Response(
                400,
                json={
                    "error_code": "invalid_credentials",
                    "msg": "private provider message",
                },
            )
        return httpx.Response(
            200,
            json={
                "user": user,
                "access_token": self.token(),
                "refresh_token": self.refresh,
                "expires_in": 300,
                "token_type": "bearer",
            },
        )


@pytest.fixture
def server(monkeypatch):
    server = AuthServer()

    def factory(**kw):
        return AsyncGoTrueClient(
            **kw,
            http_client=httpx.AsyncClient(
                transport=httpx.MockTransport(server.respond)
            ),
        )

    monkeypatch.setattr(identity, "AsyncGoTrueClient", factory)
    return server


async def test_auth_flow(api, db, server, caplog):
    client, _ = api
    credentials = {"email": "dev@example.com", "password": server.password}
    logger.addHandler(caplog.handler)
    try:
        signup = await client.post("/api/auth/signup", json=credentials)
        assert signup.json() == {"verification_required": True}
        bad = await client.post(
            "/api/auth/login", json=credentials | {"password": "wrong"}
        )
        assert bad.status_code == 401 and "private provider" not in bad.text
        login = await client.post("/api/auth/login", json=credentials)
        assert login.status_code == 200
        user = login.json()["user"]
        assert user["email_verified"] and user["user_type"] == "regular"
        again = await client.post("/api/auth/login", json=credentials)
        assert again.json()["user"] == user
        refreshed = await client.post(
            "/api/auth/refresh", json={"refresh_token": server.refresh}
        )
        assert refreshed.json()["user"] == user
        h = auth(refreshed.json()["access_token"])
        assert (await client.get("/api/auth/me", headers=h)).json() == user
        assert (await client.get("/api/profile", headers=h)).json()["diet"] is None
        assert (await client.get("/api/restaurants", headers=h)).status_code == 200
        assert (
            await client.patch("/api/profile", headers=h, json={"city": "Jaipur"})
        ).json()["city"] == "Jaipur"
        assert (
            await db.scalar(
                sa.select(sa.func.count())
                .select_from(User)
                .where(User.supabase_id == server.subject)
            )
            == 1
        )
        await db.commit()
        assert (await client.post("/api/auth/logout", headers=h)).status_code == 204
        assert (await client.get("/api/auth/me", headers=h)).status_code == 401
        assert "request_id" in caplog.text
        for secret in (
            server.password,
            server.refresh,
            h["Authorization"].split()[1],
            "private provider message",
        ):
            assert secret not in caplog.text
    finally:
        logger.removeHandler(caplog.handler)


async def test_verification_and_token_separation(api, server):
    client, _ = api
    wrong_key = AuthServer()
    for invalid in (
        server.token(exp=1),
        server.token(aud="anon"),
        server.token(iss="https://other.example/auth/v1"),
        wrong_key.token(),
        server.token(role="service_role"),
    ):
        assert (
            await client.get("/api/auth/me", headers=auth(invalid))
        ).status_code == 401
    server.confirmed = False
    assert (
        await client.get("/api/auth/me", headers=auth(server.token()))
    ).status_code == 403
    server.calls.clear()
    token = await issue(client)
    assert (await client.get("/api/auth/me", headers=auth(token))).json()[
        "user_type"
    ] == "evaluation"
    assert (
        await client.get("/api/auth/me", headers=auth("ev_" + server.token()))
    ).status_code == 401
    assert not server.calls


async def test_regular_checkout_requires_address(api, db, server):
    from app.models import Dish, Restaurant

    client, _ = api
    client.headers.update(auth(server.token()))
    restaurant = Restaurant(
        external_id="address-test",
        source="synthetic",
        name="Kitchen",
        city="Mumbai",
        latitude=19,
        longitude=73,
        available=True,
        cuisines=["Indian"],
    )
    dish = Dish(
        restaurant=restaurant,
        name="Rice",
        external_id="rice",
        price_paise=10000,
        category="meal",
        diet="veg",
        allergens=[],
        available=True,
        prep_minutes=12,
    )
    db.add(dish)
    await db.commit()
    assert (
        await client.patch(
            "/api/profile", json={"city": "Mumbai", "diet": "veg", "allergens": []}
        )
    ).status_code == 200
    assert (
        await client.post("/api/cart/items", json={"dish_id": str(dish.id)})
    ).status_code == 200
    rejected = await client.post("/api/orders/preview")
    assert rejected.json()["error"]["code"] == "CHECKOUT_VALIDATION_FAILED"
    assert (await client.post("/api/addresses", json=ADDRESS)).status_code == 201
    quote = (await client.post("/api/orders/preview")).json()
    assert not quote["delivery_destination"]["simulated"]
    order = await client.post(
        "/api/orders", json={"confirmation_id": quote["confirmation_id"]}
    )
    assert (
        order.status_code == 200
        and order.json()["delivery_destination"]["details"] == ADDRESS["details"]
    )
