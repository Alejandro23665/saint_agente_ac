"""Pruebas de Fase 2 Módulo 04: plantillas y campañas de WhatsApp, audiencia, estados y RLS."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.session import tenant_session
from app.models import ChannelInstance, Contact
from app.models.enums import Channel, ChannelProvider, InstanceStatus
from app.services import campaigns
from tests.test_auth import create_user
from tests.test_inbox import AGENT, chat, headers_for, setup
from tests.test_inbox import client as client
from tests.test_inbox import jwt_secret as jwt_secret
from tests.test_inbox import queue as queue


async def test_campaigns_templates_audience_permissions_rls_and_strict_states(
    client, owner_engine, app_engine
):
    tenant, owner = await setup(owner_engine)
    _, outsider = await setup(owner_engine)
    agent = await create_user(owner_engine, (tenant, AGENT))
    owner_headers = await headers_for(client, owner)
    agent_headers = await headers_for(client, agent)
    other_headers = await headers_for(client, outsider)

    # Agente no puede crear plantillas ni campañas
    assert (
        await client.post(
            "/campaigns/templates",
            json={"name": "promo_verano", "body_text": "Hola {{1}}, promo activa."},
            headers=agent_headers,
        )
    ).status_code == 403

    # Sin WhatsApp Cloud API oficial, sync informa 409 en vez de simular aprobación
    assert (
        await client.post("/campaigns/templates/sync", headers=owner_headers)
    ).status_code == 409

    # Dueño crea plantilla -> siempre nace en 'pending' (nunca 'approved')
    tpl_resp = await client.post(
        "/campaigns/templates",
        json={
            "name": "promo_clientes",
            "language": "es",
            "category": "marketing",
            "body_text": "Hola {{1}}, tenemos descuento especial.",
        },
        headers=owner_headers,
    )
    assert tpl_resp.status_code == 201, tpl_resp.text
    tpl = tpl_resp.json()
    assert tpl["meta_status"] == "pending"

    # Aislamiento RLS: otro negocio no ve plantillas ni campañas
    assert (await client.get("/campaigns/templates", headers=other_headers)).json() == []
    assert (await client.get("/campaigns", headers=other_headers)).json() == []

    # Crear contactos con distintos estados de consentimiento y duplicados
    conv1 = await chat(owner_engine, tenant, name="Ana Consentida")
    conv2 = await chat(owner_engine, tenant, name="Luis Sin Consentimiento")
    conv3 = await chat(owner_engine, tenant, name="Pedro Baja")
    conv4 = await chat(owner_engine, tenant, name="Ana Duplicada")
    factory = async_sessionmaker(app_engine, expire_on_commit=False, class_=AsyncSession)
    now = datetime.now(UTC)

    async with tenant_session(tenant.id, factory=factory) as session:
        await session.execute(
            update(Contact)
            .where(Contact.id == conv1.contact_id)
            .values(opted_in_at=now, phone_e164="+584121110001")
        )
        # conv2 queda sin opted_in_at (sin consentimiento)
        await session.execute(
            update(Contact)
            .where(Contact.id == conv2.contact_id)
            .values(opted_in_at=None, phone_e164="+584121110002")
        )
        # conv3 dado de baja
        await session.execute(
            update(Contact)
            .where(Contact.id == conv3.contact_id)
            .values(opted_out_at=now, phone_e164="+584121110003")
        )
        # conv4 mismo teléfono que conv1 (duplicado)
        await session.execute(
            update(Contact)
            .where(Contact.id == conv4.contact_id)
            .values(opted_in_at=now, phone_e164="+584121110001")
        )

    # Vista previa de audiencia: solo 1 elegible, excluye sin consentimiento, baja y duplicado
    prev_resp = await client.post(
        "/campaigns/audience/preview",
        json={"filters": {}, "contact_cooldown_hours": 72},
        headers=owner_headers,
    )
    assert prev_resp.status_code == 200, prev_resp.text
    prev = prev_resp.json()
    assert prev["eligible"] == 1
    assert prev["excluded_no_consent"] == 1
    assert prev["excluded_opted_out"] == 1
    assert prev["excluded_duplicate"] == 1

    # Crear borrador de campaña
    camp_resp = await client.post(
        "/campaigns",
        json={
            "name": "Campaña Clientes VIP",
            "template_id": tpl["id"],
            "channel_instance_id": str(conv1.channel_instance_id),
            "audience_filters": {},
            "rate_limit_per_minute": 10,
            "contact_cooldown_hours": 72,
        },
        headers=owner_headers,
    )
    assert camp_resp.status_code == 201, camp_resp.text
    camp = camp_resp.json()
    assert camp["status"] == "draft"
    assert camp["audience_snapshot"]["eligible"] == 1

    # No permite programar mientras la plantilla esté en 'pending'
    blocked_sched = await client.post(
        f"/campaigns/{camp['id']}/schedule", json={}, headers=owner_headers
    )
    assert blocked_sched.status_code == 409

    # Simular sincronización confirmada desde Meta y canal META_CLOUD OPEN
    async with tenant_session(tenant.id, factory=factory) as session:
        await session.execute(
            update(ChannelInstance)
            .where(ChannelInstance.id == conv1.channel_instance_id)
            .values(
                channel=Channel.WHATSAPP,
                provider=ChannelProvider.META_CLOUD,
                status=InstanceStatus.OPEN,
            )
        )
        synced = await campaigns.apply_meta_template_sync(
            session,
            tenant.id,
            conv1.channel_instance_id,
            [
                {
                    "id": "meta_tpl_123",
                    "name": "promo_clientes",
                    "language": "es",
                    "status": "APPROVED",
                    "category": "MARKETING",
                }
            ],
        )
        assert synced == 1

    # Aprobar y programar campaña
    assert (
        await client.post(f"/campaigns/{camp['id']}/approve", headers=owner_headers)
    ).status_code == 200
    sched = await client.post(
        f"/campaigns/{camp['id']}/schedule", json={}, headers=owner_headers
    )
    assert sched.status_code == 200, sched.text
    assert sched.json()["status"] == "scheduled"
    assert sched.json()["metrics"]["pending"] == 1

    # Ejecutar lote con sender inyectado de prueba (sin envío externo real)
    async def fake_sender(_inst, _tpl, _rec):
        return "wamid.TEST_001"

    sent_n = await campaigns.process_campaign_batch(
        uuid.UUID(camp["id"]), tenant.id, sender=fake_sender, factory=factory
    )
    assert sent_n == 1

    # Verifica separación estricta: accepted=1, delivered=0, read=0
    after_send = (await client.get(f"/campaigns/{camp['id']}", headers=owner_headers)).json()
    assert after_send["status"] == "completed"
    assert after_send["metrics"]["accepted"] == 1
    assert after_send["metrics"]["delivered"] == 0
    assert after_send["metrics"]["read"] == 0

    # Confirmaciones posteriores del canal avanzan delivered -> read -> replied
    recs_before = (
        await client.get(f"/campaigns/{camp['id']}/recipients", headers=owner_headers)
    ).json()
    assert len(recs_before) == 1
    recipient_contact_id = uuid.UUID(recs_before[0]["contact_id"])
    assert recipient_contact_id in {conv1.contact_id, conv4.contact_id}

    async with tenant_session(tenant.id, factory=factory) as session:
        assert await campaigns.record_delivery_status(session, "wamid.TEST_001", "delivered") == 1
        assert await campaigns.record_delivery_status(session, "wamid.TEST_001", "read") == 1
        assert await campaigns.record_reply_for_contact(session, recipient_contact_id) == 1

    final_camp = (await client.get(f"/campaigns/{camp['id']}", headers=owner_headers)).json()
    assert final_camp["metrics"]["replied"] == 1
    recs = (
        await client.get(f"/campaigns/{camp['id']}/recipients", headers=owner_headers)
    ).json()
    assert len(recs) == 1
    assert recs[0]["status"] == "replied"
    assert recs[0]["accepted_at"] is not None
    assert recs[0]["delivered_at"] is not None
    assert recs[0]["read_at"] is not None
    assert recs[0]["replied_at"] is not None
