"""Pruebas de ciclo comercial (Demo/Pago/Suspendido), Superadmin y parches de seguridad."""

import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.api.auth import get_redis
from app.api.webhooks import get_session_factory
from app.core.auth_tokens import create_access_token, hash_password, verify_password
from app.core.config import get_settings
from app.core.redis import create_redis
from app.db.session import tenant_session
from app.main import create_app
from app.models import (
    LLMRun,
    Message,
    Tenant,
    TenantMembership,
    User,
)
from app.models.enums import (
    ContentType,
    LLMRunStatus,
    MembershipRole,
    MessageDirection,
    MessageStatus,
    SenderType,
    SubscriptionStatus,
)
from app.services import bot_reply, registration, subscription
from app.services.members import ConflictError, Member, PermissionDeniedError
from tests.factories import create_contact, create_conversation, create_instance, create_tenant


@pytest.fixture
def factory(app_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(app_engine, expire_on_commit=False)


def build_app(factory, redis):
    app = create_app()
    app.dependency_overrides[get_session_factory] = lambda: factory
    app.dependency_overrides[get_redis] = lambda: redis
    return app


# --- 1. Lógica de suscripción y pausa automática del bot ---


def test_compute_snapshot_estados() -> None:
    now = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)

    demo_ok = subscription.compute_snapshot(
        is_active=True,
        subscription_status=SubscriptionStatus.DEMO,
        plan=None,
        trial_ends_at=now + timedelta(days=3),
        paid_until=None,
        demo_ai_limit=150,
        ai_replies_used=10,
        now=now,
    )
    assert demo_ok.effective_status == subscription.EffectiveSubscriptionStatus.DEMO
    assert demo_ok.bot_allowed is True
    assert demo_ok.days_left == 3

    demo_exp = subscription.compute_snapshot(
        is_active=True,
        subscription_status=SubscriptionStatus.DEMO,
        plan=None,
        trial_ends_at=now - timedelta(minutes=1),
        paid_until=None,
        demo_ai_limit=150,
        ai_replies_used=10,
        now=now,
    )
    assert demo_exp.effective_status == subscription.EffectiveSubscriptionStatus.DEMO_EXPIRED
    assert demo_exp.bot_allowed is False

    demo_cap = subscription.compute_snapshot(
        is_active=True,
        subscription_status=SubscriptionStatus.DEMO,
        plan=None,
        trial_ends_at=now + timedelta(days=5),
        paid_until=None,
        demo_ai_limit=150,
        ai_replies_used=150,
        now=now,
    )
    assert demo_cap.effective_status == subscription.EffectiveSubscriptionStatus.DEMO_LIMIT_REACHED
    assert demo_cap.bot_allowed is False

    suspended = subscription.compute_snapshot(
        is_active=True,
        subscription_status=SubscriptionStatus.SUSPENDED,
        plan="Pro",
        trial_ends_at=None,
        paid_until=None,
        demo_ai_limit=150,
        ai_replies_used=0,
        now=now,
    )
    assert suspended.effective_status == subscription.EffectiveSubscriptionStatus.SUSPENDED
    assert suspended.bot_allowed is False


async def test_bot_no_responde_si_demo_vencio_o_esta_suspendido(owner_engine, factory) -> None:
    async with AsyncSession(owner_engine) as s, s.begin():
        tenant = await create_tenant(s)
        tenant.subscription_status = SubscriptionStatus.DEMO
        tenant.trial_ends_at = datetime.now(UTC) - timedelta(hours=1)
        contact = await create_contact(s, tenant)
        instance = await create_instance(s, tenant)
        conv = await create_conversation(s, tenant, instance, contact)
        s.add(
            Message(
                tenant_id=tenant.id,
                conversation_id=conv.id,
                channel_instance_id=instance.id,
                direction=MessageDirection.INBOUND,
                sender_type=SenderType.CONTACT,
                content_type=ContentType.TEXT,
                text="Hola, ¿tienen pan?",
                status=MessageStatus.RECEIVED,
                created_at=datetime.now(UTC) - timedelta(seconds=30),
            )
        )
        tenant_id, conv_id = tenant.id, conv.id

    res = await bot_reply.answer_conversation(conv_id, tenant_id, factory=factory)
    assert res.outcome is bot_reply.ReplyOutcome.NOT_BOT


# --- 2. Parches de seguridad en registro (S-03 y S-04) ---


async def test_registro_publico_nace_en_demo_y_limita_a_un_negocio(factory) -> None:
    acc = await registration.create_account(
        email=f"demo-{uuid.uuid4().hex[:8]}@ejemplo.com",
        password="clave-muy-segura-123",
        full_name="Carlos Demo",
        factory=factory,
    )
    tenant_id = await registration.create_business(
        acc.user.id, business_name="Café Demo", factory=factory
    )
    async with tenant_session(tenant_id, acc.user.id, factory=factory) as s:
        t = await s.get_one(Tenant, tenant_id)
        assert t.subscription_status is SubscriptionStatus.DEMO
        assert t.trial_ends_at is not None
        assert t.demo_ai_limit == get_settings().default_demo_ai_limit

    with pytest.raises(ConflictError):
        await registration.create_business(
            acc.user.id, business_name="Segundo Negocio", factory=factory
        )


async def test_enlace_vip_vincula_negocio_y_aplica_estado_inicial(factory) -> None:
    _info, url = await registration.create_link(
        plan="Pro",
        initial_status=SubscriptionStatus.ACTIVE,
        factory=factory,
    )
    token = url.rsplit("#", 1)[-1]
    acc = await registration.create_account(
        token,
        email=f"vip-{uuid.uuid4().hex[:8]}@ejemplo.com",
        password="clave-muy-segura-123",
        full_name="Laura VIP",
        factory=factory,
    )
    tenant_id = await registration.create_business(
        acc.user.id, business_name="Tienda VIP", factory=factory
    )
    async with tenant_session(tenant_id, acc.user.id, factory=factory) as s:
        t = await s.get_one(Tenant, tenant_id)
        assert t.subscription_status is SubscriptionStatus.ACTIVE
        assert t.plan == "Pro"

    links = await registration.list_links(factory=factory)
    assert any(l.used_tenant_name == "Tienda VIP" for l in links)


async def test_agente_no_puede_editar_ubicacion_ni_comercial_por_rutas_registro(
    owner_engine, factory
) -> None:
    async with AsyncSession(owner_engine) as s, s.begin():
        tenant = await create_tenant(s)
        agent_user = User(
            email=f"agente-{uuid.uuid4().hex[:8]}@negocio.com",
            full_name="Agente Soporte",
            password_hash=hash_password("clave-segura-123"),
        )
        s.add(agent_user)
        await s.flush()
        s.add(
            TenantMembership(
                tenant_id=tenant.id, user_id=agent_user.id, role=MembershipRole.AGENT
            )
        )
        tenant_id, user_id = tenant.id, agent_user.id

    agent_member = Member(user_id=user_id, tenant_id=tenant_id, role=MembershipRole.AGENT)
    with pytest.raises(PermissionDeniedError):
        await registration.save_commercial(
            user_id,
            tenant_id,
            business_hours={"days": {"mon": [["08:00", "17:00"]]}},
            payment_methods=[],
            delivery_methods=[],
            member=agent_member,
            factory=factory,
        )

    access, _ = create_access_token(user_id, tenant_id, MembershipRole.AGENT.value)
    app = build_app(factory, None)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.put(
            "/registration/business/commercial",
            json={"business_hours": {"days": {"mon": [["08:00", "17:00"]]}}},
            headers={"Authorization": f"Bearer {access}"},
        )
        assert r.status_code == 403


# --- 3. Panel Superadmin (/admin/tenants y /admin/users) ---


async def test_api_superadmin_gestiona_negocios_y_resetea_clave(owner_engine, factory) -> None:
    redis = create_redis(get_settings().redis_url)
    async with AsyncSession(owner_engine) as s, s.begin():
        staff = User(
            email=f"super-{uuid.uuid4().hex[:8]}@saint.ai",
            full_name="Super Admin",
            password_hash=hash_password("clave-super-123"),
            is_platform_admin=True,
        )
        client_user = User(
            email=f"dueno-{uuid.uuid4().hex[:8]}@cliente.com",
            full_name="Dueño Cliente",
            password_hash=hash_password("clave-vieja-123"),
        )
        tenant = await create_tenant(s)
        tenant.subscription_status = SubscriptionStatus.DEMO
        tenant.trial_ends_at = datetime.now(UTC) + timedelta(days=7)
        s.add_all([staff, client_user])
        await s.flush()
        s.add(
            TenantMembership(
                tenant_id=tenant.id, user_id=client_user.id, role=MembershipRole.OWNER
            )
        )
        s.add(
            LLMRun(
                tenant_id=tenant.id,
                model="test",
                status=LLMRunStatus.OK,
                input_tokens=10,
                output_tokens=10,
            )
        )
        staff_id, client_id, tenant_id = staff.id, client_user.id, tenant.id

    access, _ = create_access_token(staff_id)
    headers = {"Authorization": f"Bearer {access}"}
    app = build_app(factory, redis)
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.get("/admin/tenants", headers=headers)
            assert r.status_code == 200
            found = next(t for t in r.json() if t["id"] == str(tenant_id))
            assert found["effective_status"] == "demo"
            assert found["ai_replies_total"] == 1

            # Marcar como Activo por pago
            r = await client.patch(
                f"/admin/tenants/{tenant_id}",
                json={
                    "subscription_status": "active",
                    "plan": "Pro",
                    "demo_ai_limit": 150,
                    "is_active": True,
                    "admin_notes": "Pagó por Zelle",
                },
                headers=headers,
            )
            assert r.status_code == 200
            assert r.json()["effective_status"] == "active"
            assert r.json()["plan"] == "Pro"
            assert r.json()["admin_notes"] == "Pagó por Zelle"

            # Listar usuarios y restablecer contraseña
            r = await client.get("/admin/users", params={"q": "Dueño Cliente"}, headers=headers)
            assert r.status_code == 200
            assert any(u["id"] == str(client_id) for u in r.json())

            r = await client.post(f"/admin/users/{client_id}/reset-password", headers=headers)
            assert r.status_code == 200
            temp_pw = r.json()["temporary_password"]
            assert len(temp_pw) >= 12
    finally:
        await redis.aclose()

    async with AsyncSession(owner_engine) as s:
        refreshed = await s.scalar(select(User).where(User.id == client_id))
        assert verify_password(temp_pw, refreshed.password_hash)
