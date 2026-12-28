"""Conectar Instagram desde el panel (bloque Instagram), con Meta simulado."""

import uuid
from collections.abc import AsyncIterator, Iterator

import httpx
import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.api.auth import get_redis
from app.api.instagram import get_instagram
from app.api.webhooks import get_session_factory
from app.core.config import get_settings
from app.core.security import decrypt
from app.integrations.instagram import Account, LongToken, ShortToken
from app.main import create_app
from app.models import AuditLog, ChannelInstance
from app.models.enums import Channel, ChannelProvider, InstanceStatus, MembershipRole
from tests.test_auth import SECRET, Person, bearer, create_user, login, new_tenant

OWNER, ADMIN, AGENT = MembershipRole.OWNER, MembershipRole.ADMIN, MembershipRole.AGENT


@pytest.fixture(autouse=True)
def settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("FERNET_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("META_APP_ID", "123456")
    monkeypatch.setenv("META_APP_SECRET", "secreto")
    monkeypatch.setenv("META_VERIFY_TOKEN", "verifica")
    monkeypatch.setenv("META_REDIRECT_URI", "http://127.0.0.1:8000/instagram/callback")
    monkeypatch.setenv("META_LOGIN_CONFIG_ID", "")
    monkeypatch.setenv("INSTAGRAM_APP_ID", "")
    monkeypatch.setenv("INSTAGRAM_APP_SECRET", "")
    get_settings.cache_clear()
    monkeypatch.setattr(get_settings(), "jwt_secret", SecretStr(SECRET))
    yield
    get_settings.cache_clear()


class FakeInstagram:
    """Lo mínimo del cliente de Instagram para la conexión; recuerda lo que le pidieron."""

    def __init__(self) -> None:
        self.user_id = str(uuid.uuid4().int)
        self.subscribed: list[str] = []
        self.unsubscribed: list[str] = []
        self.code: str | None = None
        self.state_seen: str | None = None

    async def exchange_code(self, code: str, redirect_uri: str) -> ShortToken:
        self.code = code
        assert redirect_uri.endswith("/instagram/callback")
        return ShortToken(access_token="corto", user_id=self.user_id)

    async def long_lived_token(self, short_token: str) -> LongToken:
        assert short_token == "corto"
        return LongToken(access_token="token-largo", expires_in=5_183_944)

    async def me(self, token: str) -> Account:
        assert token == "token-largo"
        return Account(user_id=self.user_id, username="panaderia")

    async def subscribe(self, token: str) -> None:
        self.subscribed.append(token)

    async def unsubscribe(self, token: str) -> None:
        self.unsubscribed.append(token)


@pytest.fixture
def meta() -> FakeInstagram:
    return FakeInstagram()


@pytest.fixture
async def client(app_engine: AsyncEngine, meta: FakeInstagram) -> AsyncIterator[httpx.AsyncClient]:
    factory = async_sessionmaker(app_engine, expire_on_commit=False)
    redis = Redis.from_url(get_settings().redis_url)

    async def fake_instagram() -> AsyncIterator[FakeInstagram]:
        yield meta

    app = create_app()
    app.dependency_overrides[get_session_factory] = lambda: factory
    app.dependency_overrides[get_redis] = lambda: redis
    app.dependency_overrides[get_instagram] = fake_instagram
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://panel.test") as c:
        yield c
    keys = [k async for k in redis.scan_iter("saint:ig-state:*")]
    if keys:
        await redis.delete(*keys)
    await redis.aclose()


async def headers_for(client: httpx.AsyncClient, person: Person) -> dict[str, str]:
    return bearer(await login(client, person.email))


async def business(owner_engine: AsyncEngine, role: MembershipRole = OWNER):
    tenant = await new_tenant(owner_engine, "Panaderia")
    return tenant, await create_user(owner_engine, (tenant, role))


async def state_from(client: httpx.AsyncClient, headers: dict[str, str]) -> str:
    url = (await client.get("/instagram/connect", headers=headers)).json()["url"]
    from urllib.parse import parse_qs, urlparse

    return parse_qs(urlparse(url).query)["state"][0]


async def accounts(owner_engine: AsyncEngine, tenant_id) -> list[ChannelInstance]:
    async with AsyncSession(owner_engine) as s:
        rows = await s.scalars(
            select(ChannelInstance).where(ChannelInstance.tenant_id == tenant_id)
        )
        return list(rows)


async def test_conectar_crea_la_cuenta_y_vuelve_al_panel(client, owner_engine, meta) -> None:
    tenant, owner = await business(owner_engine)
    headers = await headers_for(client, owner)

    url = (await client.get("/instagram/connect", headers=headers)).json()["url"]
    assert url.startswith("https://www.instagram.com/oauth/authorize?")
    assert "client_id=123456" in url and "instagram_business_manage_messages" in url
    state = await state_from(client, headers)

    # Instagram devuelve al navegador con el código; el callback no lleva sesión.
    response = await client.get("/instagram/callback", params={"code": "el-codigo", "state": state})
    assert response.status_code == 303
    assert response.headers["location"].endswith("/cuenta/instagram?ok=1")
    assert meta.code == "el-codigo" and meta.subscribed == ["token-largo"]

    rows = await accounts(owner_engine, tenant.id)
    assert len(rows) == 1
    row = rows[0]
    assert row.channel is Channel.INSTAGRAM and row.provider is ChannelProvider.META_CLOUD
    assert row.display_identifier == "@panaderia" and row.status is InstanceStatus.OPEN
    assert row.settings["ig_user_id"] == meta.user_id
    assert row.settings["token_expires_at"] and row.evolution_instance_name is None
    assert decrypt(row.instance_token_encrypted) == "token-largo"
    # Nada secreto sale por la API.
    listed = (await client.get("/instagram", headers=headers)).json()
    assert len(listed) == 1
    assert listed[0]["username"] == "@panaderia" and "token" not in response.text


async def test_el_state_es_de_un_solo_uso(client, owner_engine) -> None:
    tenant, owner = await business(owner_engine)
    headers = await headers_for(client, owner)
    state = await state_from(client, headers)

    first = await client.get("/instagram/callback", params={"code": "c", "state": state})
    assert first.status_code == 303 and "ok=1" in first.headers["location"]
    # El mismo state ya no sirve.
    again = await client.get("/instagram/callback", params={"code": "c", "state": state})
    assert "error=" in again.headers["location"]
    assert len(await accounts(owner_engine, tenant.id)) == 1


async def test_callback_sin_state_o_cancelado_no_crea_nada(client, owner_engine) -> None:
    tenant, owner = await business(owner_engine)
    await headers_for(client, owner)

    missing = await client.get("/instagram/callback", params={"code": "c", "state": "no-existe"})
    assert "error=" in missing.headers["location"]
    cancelled = await client.get(
        "/instagram/callback",
        params={"error": "access_denied", "error_description": "El negocio canceló"},
    )
    assert "El%20negocio%20cancel%C3%B3" in cancelled.headers["location"]
    assert await accounts(owner_engine, tenant.id) == []


async def test_desconectar_borra_el_token_y_solo_el_dueno(client, owner_engine, meta) -> None:
    tenant, owner = await business(owner_engine)
    headers = await headers_for(client, owner)
    await client.get(
        "/instagram/callback", params={"code": "c", "state": await state_from(client, headers)}
    )
    account_id = (await accounts(owner_engine, tenant.id))[0].id

    # Un agente no puede desconectar.
    agent = await create_user(owner_engine, (tenant, AGENT))
    agent_headers = await headers_for(client, agent)
    assert (
        await client.delete(f"/instagram/{account_id}", headers=agent_headers)
    ).status_code == 403

    response = await client.delete(f"/instagram/{account_id}", headers=headers)
    assert response.status_code == 204
    assert meta.unsubscribed == ["token-largo"]
    row = (await accounts(owner_engine, tenant.id))[0]
    assert row.deleted_at is not None and row.instance_token_encrypted is None
    assert (await client.get("/instagram", headers=headers)).json() == []

    async with AsyncSession(owner_engine) as s:
        actions = list(
            await s.scalars(
                select(AuditLog.action)
                .where(AuditLog.tenant_id == tenant.id)
                .order_by(AuditLog.created_at)
            )
        )
    assert actions == ["instagram.connect", "instagram.disconnect"]


async def test_sin_configurar_no_deja_conectar(client, owner_engine, monkeypatch) -> None:
    _, owner = await business(owner_engine)
    headers = await headers_for(client, owner)
    monkeypatch.setattr(get_settings(), "meta_app_id", "")
    response = await client.get("/instagram/connect", headers=headers)
    assert response.status_code == 422 and "META_APP_ID" in response.json()["detail"]


async def test_un_agente_no_puede_empezar_la_conexion(client, owner_engine) -> None:
    _, agent = await business(owner_engine, AGENT)
    headers = await headers_for(client, agent)
    assert (await client.get("/instagram/connect", headers=headers)).status_code == 403


async def test_metodos_disponibles_segun_claves(client, owner_engine, monkeypatch) -> None:
    _, owner = await business(owner_engine)
    headers = await headers_for(client, owner)

    # Con META_APP_ID/SECRET (del fixture): ambos métodos están activos.
    both = await client.get("/instagram/methods", headers=headers)
    assert both.status_code == 200 and both.json() == {"instagram": True, "facebook": True}

    # Solo INSTAGRAM_APP_ID/SECRET (sin META_*): Instagram sí, Facebook no.
    monkeypatch.setattr(get_settings(), "meta_app_id", "")
    monkeypatch.setattr(get_settings(), "instagram_app_id", "ig-999")
    monkeypatch.setattr(get_settings(), "instagram_app_secret", SecretStr("ig-sec"))
    only_ig = await client.get("/instagram/methods", headers=headers)
    assert only_ig.status_code == 200 and only_ig.json() == {"instagram": True, "facebook": False}


async def test_inicio_de_sesion_unificado_usa_config_id_y_guarda_cuenta(
    client, owner_engine, monkeypatch
) -> None:
    """Con META_LOGIN_CONFIG_ID: /connect usa config_id y /methods oculta Facebook."""
    tenant, owner = await business(owner_engine)
    headers = await headers_for(client, owner)
    monkeypatch.setattr(get_settings(), "meta_login_config_id", "1642533234037369")

    # Con Unified Login basta un solo botón (oculta el de Facebook aparte).
    methods = await client.get("/instagram/methods", headers=headers)
    assert methods.status_code == 200 and methods.json() == {"instagram": True, "facebook": False}

    res = await client.get("/instagram/connect", headers=headers)
    assert res.status_code == 200
    url = res.json()["url"]
    assert "www.facebook.com/" in url and "dialog/oauth" in url
    assert "config_id=1642533234037369" in url
    assert "client_id=123456" in url
