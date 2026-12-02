"""Registro: crear la cuenta (usuario) y luego el negocio con los pasos.

Se prueba el servicio y las rutas. Redis se usa solo en la ruta de cuenta (freno de intentos).
"""

import uuid
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.api.auth import get_redis
from app.api.webhooks import get_session_factory
from app.core.auth_tokens import create_access_token, hash_password
from app.core.config import get_settings
from app.core.redis import create_redis
from app.core.security import hash_secret
from app.db.session import tenant_session
from app.main import create_app
from app.models import RegistrationLink, Tenant, TenantMembership, User
from app.models.enums import MembershipRole
from app.services import registration
from app.services.members import InvalidInputError

HOURS = {"days": {"mon": [["08:00", "17:00"]]}, "after_hours_message": "Ya cerramos."}

LOCATION = {
    "address": "Calle 1",
    "city": "Caracas",
    "state": "Distrito Capital",
    "country_code": "VE",
    "timezone": "America/Caracas",
    "lat": 10.4806,
    "lng": -66.9036,
    "place_id": "ChIJ-demo",
}


def email() -> str:
    return f"nueva-{uuid.uuid4().hex[:8]}@panaderia.com"


@pytest.fixture
def factory(app_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(app_engine, expire_on_commit=False)


async def new_link(factory, **kwargs) -> str:
    _info, link = await registration.create_link(factory=factory, **kwargs)
    return link.rsplit("#", 1)[-1]


async def new_account(factory, **kwargs):
    return await registration.create_account(
        email=email(), password="clave-segura-123", full_name="Ana Dueña", factory=factory, **kwargs
    )


# --- Cuenta ---


async def test_crear_enlace_y_preview(factory) -> None:
    info, link = await registration.create_link(plan="pro", factory=factory)
    assert info.plan == "pro" and "#" in link
    preview = await registration.preview_link(link.rsplit("#", 1)[-1], factory=factory)
    assert preview.plan == "pro"


async def test_crear_cuenta_sin_negocio(factory) -> None:
    session = await new_account(factory)
    assert session.refresh_token and session.user.id is not None
    # No tiene negocios todavía.
    async with factory() as s:
        assert (
            await s.scalar(
                select(TenantMembership).where(TenantMembership.user_id == session.user.id)
            )
            is None
        )


async def test_cuenta_con_enlace_lo_marca_usado(factory) -> None:
    token = await new_link(factory)
    await registration.create_account(
        token, email=email(), password="clave-segura-123", full_name="Ana", factory=factory
    )
    async with factory() as s:
        link = await s.scalar(
            select(RegistrationLink).where(RegistrationLink.token_hash == hash_secret(token))
        )
        assert link.used_at is not None
    with pytest.raises(registration.InvalidRegistrationLinkError):
        await registration.create_account(
            token, email=email(), password="clave-segura-123", full_name="Otra", factory=factory
        )


async def test_correo_repetido(factory, owner_engine) -> None:
    mail = email()
    async with AsyncSession(owner_engine) as s, s.begin():
        s.add(
            User(email=mail, full_name="Ya Existe", password_hash=hash_password("otra-clave-larga"))
        )
    with pytest.raises(registration.EmailAlreadyExistsError):
        await registration.create_account(
            email=mail, password="clave-segura-123", full_name="Ana", factory=factory
        )


async def test_validaciones_de_cuenta(factory) -> None:
    with pytest.raises(InvalidInputError):
        await registration.create_account(
            email="no-es-correo", password="clave-segura-123", full_name="Ana", factory=factory
        )
    with pytest.raises(InvalidInputError):
        await registration.create_account(
            email=email(), password="corta", full_name="Ana", factory=factory
        )


# --- Negocio ---


async def test_crear_negocio_y_guardar_pasos(factory) -> None:
    account = await new_account(factory)
    user_id = account.user.id
    tenant_id = await registration.create_business(
        user_id,
        business_name="Sabor de Casa",
        business_type="Restaurantes y gastronomía",
        description="Comida casera para llevar.",
        factory=factory,
    )
    await registration.save_location(
        user_id, tenant_id, location=LOCATION, factory=factory
    )
    await registration.save_commercial(
        user_id,
        tenant_id,
        business_hours=HOURS,
        payment_methods=[{"kind": "pago_movil", "label": "Pago Móvil", "details": "0412..."}],
        delivery_methods=[{"kind": "delivery", "name": "Delivery", "details": None, "cost": 1.5}],
        factory=factory,
    )

    async with tenant_session(tenant_id, user_id, factory=factory) as s:
        tenant = await s.get_one(Tenant, tenant_id)
        assert tenant.name == "Sabor de Casa"
        assert tenant.business_type == "Restaurantes y gastronomía"
        assert tenant.description == "Comida casera para llevar."
        assert tenant.country_code == "VE" and tenant.timezone == "America/Caracas"
        assert tenant.location["city"] == "Caracas"
        assert tenant.location["lat"] == 10.4806
        assert tenant.location["lng"] == -66.9036
        assert tenant.location["place_id"] == "ChIJ-demo"
        assert tenant.business_hours["days"]["mon"] == [["08:00", "17:00"]]
        assert tenant.payment_methods[0]["kind"] == "pago_movil"
        assert tenant.delivery_methods[0]["cost"] == 1.5
        membership = await s.scalar(
            select(TenantMembership).where(TenantMembership.user_id == user_id)
        )
        assert membership.role is MembershipRole.OWNER


async def test_el_horario_es_obligatorio(factory) -> None:
    account = await new_account(factory)
    tenant_id = await registration.create_business(
        account.user.id, business_name="X", factory=factory
    )
    with pytest.raises(InvalidInputError):
        await registration.save_commercial(
            account.user.id,
            tenant_id,
            business_hours={"days": {}},
            payment_methods=[],
            delivery_methods=[],
            factory=factory,
        )


async def test_listar_y_anular_enlaces(factory) -> None:
    _info, _ = await registration.create_link(factory=factory)
    info, _ = await registration.create_link(plan="basico", factory=factory)
    assert any(i.id == info.id for i in await registration.list_links(factory=factory))
    await registration.revoke_link(info.id, factory=factory)
    async with factory() as s:
        link = await s.get(RegistrationLink, info.id)
    assert link.expires_at <= datetime.now(UTC)


# --- API ---


def build_app(factory, redis):
    app = create_app()
    app.dependency_overrides[get_session_factory] = lambda: factory
    app.dependency_overrides[get_redis] = lambda: redis
    return app


async def test_api_cuenta_negocio_y_admin(factory, owner_engine) -> None:
    redis = create_redis(get_settings().redis_url)
    app = build_app(factory, redis)
    transport = httpx.ASGITransport(app=app)
    mail = email()
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # Cuenta
            r = await client.post(
                "/auth/registration/account",
                json={"email": mail, "password": "clave-segura-123", "full_name": "Ana"},
            )
            assert r.status_code == 200, r.text
            assert r.json()["active_tenant"] is None
            token = r.json()["access_token"]
            auth = {"Authorization": f"Bearer {token}"}

            # Negocio
            r = await client.post(
                "/registration/business",
                json={
                    "business_name": "Sabor de Casa",
                    "business_type": "Restaurantes y gastronomía",
                },
                headers=auth,
            )
            assert r.status_code == 200, r.text
            assert r.json()["active_tenant"]["name"] == "Sabor de Casa"
            token = r.json()["access_token"]
            auth = {"Authorization": f"Bearer {token}"}

            # Pasos
            assert (
                await client.put(
                    "/registration/business/location",
                    json={"location": LOCATION},
                    headers=auth,
                )
            ).status_code == 204
            assert (
                await client.put(
                    "/registration/business/commercial",
                    json={"business_hours": HOURS, "payment_methods": [], "delivery_methods": []},
                    headers=auth,
                )
            ).status_code == 204

        # Admin (personal de la plataforma)
        async with AsyncSession(owner_engine) as s, s.begin():
            admin = User(
                email=f"staff-{uuid.uuid4().hex[:8]}@saint.ai",
                full_name="Staff",
                password_hash=hash_password("clave-staff-123"),
                is_platform_admin=True,
            )
            s.add(admin)
            await s.flush()
            admin_id = admin.id
        access, _ = create_access_token(admin_id)
        headers = {"Authorization": f"Bearer {access}"}
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            created = await client.post(
                "/admin/registration-links", json={"plan": "pro"}, headers=headers
            )
            assert created.status_code == 201 and "#" in created.json()["link"]
            assert (
                await client.get("/admin/registration-links", headers=headers)
            ).status_code == 200
    finally:
        await redis.aclose()


async def test_api_admin_sin_ser_staff(factory, owner_engine) -> None:
    async with AsyncSession(owner_engine) as s, s.begin():
        normal = User(
            email=f"normal-{uuid.uuid4().hex[:8]}@x.com",
            full_name="Normal",
            password_hash=hash_password("clave-normal-1"),
        )
        s.add(normal)
        await s.flush()
        normal_id = normal.id
    access, _ = create_access_token(normal_id)
    app = build_app(factory, None)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.get(
            "/admin/registration-links", headers={"Authorization": f"Bearer {access}"}
        )
        assert r.status_code == 403


def test_las_coordenadas_fuera_de_rango_se_rechazan() -> None:
    from app.services.members import InvalidInputError

    with pytest.raises(InvalidInputError):
        registration._clean_location({**LOCATION, "lat": 123})
    with pytest.raises(InvalidInputError):
        registration._clean_location({**LOCATION, "lng": "abc"})
    clean, _, _ = registration._clean_location({**LOCATION, "lat": None, "lng": None})
    assert clean["lat"] is None and clean["lng"] is None
