"""Conectar Instagram con Facebook Login (a través de la Página de Facebook)."""

from collections.abc import AsyncIterator, Iterator

import httpx
import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.api.auth import get_redis
from app.api.instagram import get_facebook
from app.api.webhooks import get_session_factory
from app.core.config import get_settings
from app.core.security import decrypt
from app.integrations.facebook import LongToken, Page
from app.main import create_app
from app.models import ChannelInstance
from app.models.enums import Channel, ChannelProvider, MembershipRole
from tests.test_auth import SECRET, Person, bearer, create_user, login, new_tenant

OWNER, AGENT = MembershipRole.OWNER, MembershipRole.AGENT


@pytest.fixture(autouse=True)
def settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("FERNET_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("META_APP_ID", "123456")
    monkeypatch.setenv("META_APP_SECRET", "secreto")
    monkeypatch.setenv("META_VERIFY_TOKEN", "verifica")
    monkeypatch.setenv("META_FB_REDIRECT_URI", "http://127.0.0.1:8000/instagram/facebook/callback")
    get_settings.cache_clear()
    monkeypatch.setattr(get_settings(), "jwt_secret", SecretStr(SECRET))
    yield
    get_settings.cache_clear()


def page(page_id: str, name: str, ig: str, username: str) -> Page:
    return Page(
        page_id=page_id,
        page_name=name,
        page_token=f"page-token-{page_id}",
        ig_user_id=ig,
        ig_username=username,
    )


class FakeFacebook:
    def __init__(self, pages: list[Page]) -> None:
        self._pages = pages
        self.subscribed: list[str] = []

    async def exchange_code(self, code: str, redirect_uri: str) -> str:
        assert redirect_uri.endswith("/instagram/facebook/callback")
        return "user-token"

    async def long_lived_token(self, user_token: str) -> LongToken:
        assert user_token == "user-token"
        return LongToken(access_token="user-largo", expires_in=5_183_944)

    async def pages(self, user_token: str) -> list[Page]:
        assert user_token == "user-largo"
        return self._pages

    async def subscribe_page(self, page_id: str, page_token: str) -> None:
        self.subscribed.append(page_id)

    async def unsubscribe_page(self, page_id: str, page_token: str) -> None:
        self.subscribed.append(f"off:{page_id}")


@pytest.fixture
def pages_one() -> list[Page]:
    return [page("P1", "Panadería", "1784", "panaderia")]


@pytest.fixture
async def client(
    app_engine: AsyncEngine, pages_one: list[Page]
) -> AsyncIterator[httpx.AsyncClient]:
    factory = async_sessionmaker(app_engine, expire_on_commit=False)
    redis = Redis.from_url(get_settings().redis_url)
    fake = FakeFacebook(pages_one)
    client_holder["fake"] = fake

    async def fake_facebook() -> AsyncIterator[FakeFacebook]:
        yield fake

    app = create_app()
    app.dependency_overrides[get_session_factory] = lambda: factory
    app.dependency_overrides[get_redis] = lambda: redis
    app.dependency_overrides[get_facebook] = fake_facebook
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://panel.test") as c:
        yield c
    for pattern in ("saint:ig-state:*", "saint:fb-choose:*"):
        keys = [k async for k in redis.scan_iter(pattern)]
        if keys:
            await redis.delete(*keys)
    await redis.aclose()


client_holder: dict[str, FakeFacebook] = {}


async def headers_for(client: httpx.AsyncClient, person: Person) -> dict[str, str]:
    return bearer(await login(client, person.email))


async def business(owner_engine: AsyncEngine, role: MembershipRole = OWNER):
    tenant = await new_tenant(owner_engine, "Panaderia")
    return tenant, await create_user(owner_engine, (tenant, role))


async def connect_url(client: httpx.AsyncClient, headers: dict[str, str]) -> str:
    response = await client.get("/instagram/facebook/connect", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["url"]


async def accounts(owner_engine: AsyncEngine, tenant_id) -> list[ChannelInstance]:
    async with AsyncSession(owner_engine) as s:
        rows = await s.scalars(
            select(ChannelInstance).where(ChannelInstance.tenant_id == tenant_id)
        )
        return list(rows)


def state_of(url: str) -> str:
    from urllib.parse import parse_qs, urlparse

    return parse_qs(urlparse(url).query)["state"][0]


async def test_facebook_login_con_una_pagina_conecta_directo(client, owner_engine) -> None:
    tenant, owner = await business(owner_engine)
    headers = await headers_for(client, owner)

    url = await connect_url(client, headers)
    assert url.startswith("https://www.facebook.com/") and "dialog/oauth" in url
    assert "instagram_manage_messages" in url and "pages_show_list" in url

    response = await client.get(
        "/instagram/facebook/callback", params={"code": "c", "state": state_of(url)}
    )
    assert response.status_code == 303 and response.headers["location"].endswith("?ok=1")
    assert client_holder["fake"].subscribed == ["P1"]

    row = (await accounts(owner_engine, tenant.id))[0]
    assert row.channel is Channel.INSTAGRAM and row.provider is ChannelProvider.META_CLOUD
    assert row.display_identifier == "@panaderia" and row.settings["ig_user_id"] == "1784"
    assert row.settings["connect_method"] == "facebook" and row.settings["page_id"] == "P1"
    assert decrypt(row.instance_token_encrypted) == "page-token-P1"
    listed = (await client.get("/instagram", headers=headers)).json()
    assert listed[0]["connect_method"] == "facebook" and listed[0]["username"] == "@panaderia"


async def test_facebook_login_con_varias_paginas_pide_elegir(app_engine, owner_engine) -> None:
    # Un cliente con dos Páginas: el callback no conecta, guarda las Páginas.
    factory = async_sessionmaker(app_engine, expire_on_commit=False)
    redis = Redis.from_url(get_settings().redis_url)
    fake = FakeFacebook([page("P1", "Panadería", "111", "pan1"), page("P2", "Café", "222", "cafe")])

    async def fake_facebook() -> AsyncIterator[FakeFacebook]:
        yield fake

    app = create_app()
    app.dependency_overrides[get_session_factory] = lambda: factory
    app.dependency_overrides[get_redis] = lambda: redis
    app.dependency_overrides[get_facebook] = fake_facebook
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://panel.test"
    ) as c:
        tenant, owner = await business(owner_engine)
        headers = await headers_for(c, owner)
        state = state_of(await connect_url(c, headers))

        response = await c.get("/instagram/facebook/callback", params={"code": "c", "state": state})
        assert response.status_code == 303
        location = response.headers["location"]
        assert "#facebook=" in location
        choose_state = location.split("#facebook=", 1)[1]
        assert choose_state and choose_state != state
        assert await accounts(owner_engine, tenant.id) == []

        # Sin sesión no se puede consultar ni conectar la selección.
        assert (
            await c.get("/instagram/facebook/pages", params={"state": choose_state})
        ).status_code == 401

        listed = (
            await c.get(
                "/instagram/facebook/pages", params={"state": choose_state}, headers=headers
            )
        ).json()
        assert [(p["page_id"], p["ig_username"]) for p in listed] == [
            ("P1", "@pan1"),
            ("P2", "@cafe"),
        ]

        chosen = await c.post(
            "/instagram/facebook/connect",
            json={"state": choose_state, "page_id": "P2"},
            headers=headers,
        )
        assert chosen.status_code == 200, chosen.text
        assert (
            chosen.json()["username"] == "@cafe" and chosen.json()["connect_method"] == "facebook"
        )
        row = (await accounts(owner_engine, tenant.id))[0]
        assert row.settings["page_id"] == "P2" and row.settings["ig_user_id"] == "222"
        assert fake.subscribed == ["P2"]

        # La selección es de un solo uso.
        again = await c.post(
            "/instagram/facebook/connect",
            json={"state": choose_state, "page_id": "P1"},
            headers=headers,
        )
        assert again.status_code == 422


async def test_facebook_sin_paginas_con_instagram_no_conecta(
    client, owner_engine, pages_one
) -> None:
    pages_one.clear()  # el negocio no tiene Páginas con Instagram
    tenant, owner = await business(owner_engine)
    headers = await headers_for(client, owner)
    state = state_of(await connect_url(client, headers))
    response = await client.get(
        "/instagram/facebook/callback", params={"code": "c", "state": state}
    )
    assert "error=" in response.headers["location"]
    assert await accounts(owner_engine, tenant.id) == []


async def test_facebook_callback_sin_state_no_conecta(client, owner_engine) -> None:
    tenant, owner = await business(owner_engine)
    await headers_for(client, owner)
    response = await client.get(
        "/instagram/facebook/callback", params={"code": "c", "state": "no-existe"}
    )
    assert "error=" in response.headers["location"]
    assert await accounts(owner_engine, tenant.id) == []


async def test_un_agente_no_puede_empezar_por_facebook(client, owner_engine) -> None:
    _, agent = await business(owner_engine, AGENT)
    headers = await headers_for(client, agent)
    assert (await client.get("/instagram/facebook/connect", headers=headers)).status_code == 403
