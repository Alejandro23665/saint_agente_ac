"""Pruebas de Fase 2 Módulo 02: seguimiento automático comercial, políticas y RLS."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.session import tenant_session
from app.models import (
    ChannelInstance,
    Contact,
    Conversation,
    FollowupJob,
    Message,
    SalesOpportunity,
)
from app.models.enums import (
    Channel,
    ContentType,
    InstanceStatus,
    MessageDirection,
    MessageStatus,
    SenderType,
)
from app.services import followups
from tests.test_auth import create_user
from tests.test_inbox import AGENT, chat, headers_for, setup
from tests.test_inbox import client as client
from tests.test_inbox import jwt_secret as jwt_secret
from tests.test_inbox import queue as queue


async def test_followups_rules_permissions_rls_review_and_execution(
    client, owner_engine, app_engine
):
    tenant, owner = await setup(owner_engine)
    _, outsider = await setup(owner_engine)
    agent = await create_user(owner_engine, (tenant, AGENT))
    owner_headers = await headers_for(client, owner)
    agent_headers = await headers_for(client, agent)
    other_headers = await headers_for(client, outsider)

    # Agente no puede crear reglas ni pausar todas
    assert (
        await client.post(
            "/followups/rules",
            json={
                "name": "Regla agente",
                "trigger_type": "conversation_no_reply",
                "delay_minutes": 60,
                "message_template": "Hola {nombre}",
            },
            headers=agent_headers,
        )
    ).status_code == 403
    assert (await client.post("/followups/pause-all", headers=agent_headers)).status_code == 403

    # Dueño crea regla con revisión previa
    created = await client.post(
        "/followups/rules",
        json={
            "name": "Recordatorio 1h sin respuesta",
            "trigger_type": "conversation_no_reply",
            "delay_minutes": 60,
            "respect_business_hours": False,
            "message_template": "Hola {nombre}, ¿te ayudamos a completar tu pedido?",
            "requires_review": True,
            "max_per_target": 1,
            "cooldown_hours": 24,
        },
        headers=owner_headers,
    )
    assert created.status_code == 201, created.text
    rule = created.json()

    # Aislamiento RLS: otro negocio no ve reglas ni seguimientos
    assert (await client.get("/followups/rules", headers=other_headers)).json() == []
    assert (await client.get("/followups", headers=other_headers)).json() == []

    # Preparar conversación donde el último mensaje es saliente hace 2 h (y el canal está OPEN)
    conversation = await chat(owner_engine, tenant)
    three_hours_ago = datetime.now(UTC) - timedelta(hours=3)
    two_hours_ago = datetime.now(UTC) - timedelta(hours=2)
    factory = async_sessionmaker(app_engine, expire_on_commit=False, class_=AsyncSession)
    async with tenant_session(tenant.id, factory=factory) as session:
        await session.execute(
            update(ChannelInstance)
            .where(ChannelInstance.id == conversation.channel_instance_id)
            .values(status=InstanceStatus.OPEN)
        )
        await session.execute(
            update(Message)
            .where(Message.conversation_id == conversation.id)
            .values(created_at=three_hours_ago)
        )
        msg = Message(
            tenant_id=tenant.id,
            conversation_id=conversation.id,
            channel_instance_id=conversation.channel_instance_id,
            direction=MessageDirection.OUTBOUND,
            sender_type=SenderType.BOT,
            content_type=ContentType.TEXT,
            text="Aquí tienes el presupuesto",
            status=MessageStatus.SENT,
            created_at=two_hours_ago,
        )
        session.add(msg)
        await session.execute(
            update(Conversation)
            .where(Conversation.id == conversation.id)
            .values(
                last_inbound_at=three_hours_ago,
                last_message_at=two_hours_ago,
                last_outbound_at=two_hours_ago,
            )
        )

    # Descubrimiento + idempotencia (segunda corrida no duplica)
    n1 = await followups.discover_for_tenant(tenant.id, factory=factory)
    n2 = await followups.discover_for_tenant(tenant.id, factory=factory)
    assert n1 == 1
    assert n2 == 0

    jobs = (await client.get("/followups?status=pending_review", headers=agent_headers)).json()
    assert len(jobs) == 1
    job = jobs[0]
    assert job["rule_id"] == rule["id"]
    assert job["status"] == "pending_review"

    # Asesor edita el texto y aprueba para programar
    approved = await client.post(
        f"/followups/{job['id']}/approve",
        json={
            "message": "Hola, ¿pudiste revisar el presupuesto?",
            "scheduled_for": (datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
        },
        headers=agent_headers,
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "scheduled"
    assert approved.json()["rendered_body"] == "Hola, ¿pudiste revisar el presupuesto?"

    # Worker ejecuta el seguimiento y encola mensaje en outbox (sin envío real externo)
    due = await followups.find_due_jobs(factory=factory)
    assert any(jid == uuid.UUID(job["id"]) for jid, _ in due)
    conv_id, out_msg_id = await followups.execute_due_job(
        uuid.UUID(job["id"]), tenant.id, factory=factory
    )
    assert conv_id == conversation.id
    assert out_msg_id is not None

    sent_jobs = (await client.get("/followups?status=sent", headers=owner_headers)).json()
    assert len(sent_jobs) == 1
    assert sent_jobs[0]["outbound_message_id"] == str(out_msg_id)


async def test_followups_auto_cancel_on_optout_human_take_opportunity_change_and_ig_window(
    client, owner_engine, app_engine
):
    tenant, owner = await setup(owner_engine)
    owner_headers = await headers_for(client, owner)
    factory = async_sessionmaker(app_engine, expire_on_commit=False, class_=AsyncSession)

    # Crear embudo y oportunidad inactiva
    pipe = (
        await client.post("/pipelines", json={"name": "Comercial"}, headers=owner_headers)
    ).json()
    s1, s2 = pipe["stages"][0]["id"], pipe["stages"][1]["id"]
    conversation = await chat(owner_engine, tenant)
    opp = (
        await client.post(
            "/pipelines/opportunities",
            json={
                "pipeline_id": pipe["id"],
                "stage_id": s1,
                "contact_id": str(conversation.contact_id),
                "conversation_id": str(conversation.id),
                "title": "Cotización equipos",
            },
            headers=owner_headers,
        )
    ).json()

    rule = (
        await client.post(
            "/followups/rules",
            json={
                "name": "Seguimiento oportunidad 30m",
                "trigger_type": "opportunity_inactive",
                "pipeline_id": pipe["id"],
                "stage_id": s1,
                "delay_minutes": 30,
                "respect_business_hours": False,
                "message_template": "Hola {nombre}, ¿avanzamos con {oportunidad}?",
                "requires_review": False,
                "max_per_target": 2,
                "cooldown_hours": 1,
            },
            headers=owner_headers,
        )
    ).json()

    old_ts = datetime.now(UTC) - timedelta(hours=3)
    async with tenant_session(tenant.id, factory=factory) as session:
        await session.execute(
            update(ChannelInstance)
            .where(ChannelInstance.id == conversation.channel_instance_id)
            .values(status=InstanceStatus.OPEN)
        )
        await session.execute(
            update(SalesOpportunity)
            .where(SalesOpportunity.id == uuid.UUID(opp["id"]))
            .values(updated_at=old_ts)
        )

    assert await followups.discover_for_tenant(tenant.id, factory=factory) == 1

    # Cambiar etapa cancela automáticamente el seguimiento programado
    moved = await client.patch(
        f"/pipelines/opportunities/{opp['id']}",
        json={"stage_id": s2},
        headers=owner_headers,
    )
    assert moved.status_code == 200
    jobs = (await client.get("/followups?status=cancelled", headers=owner_headers)).json()
    assert len(jobs) == 1
    assert jobs[0]["cancel_reason"] == "opportunity_changed"

    # Si el contacto está dado de baja, no se programa nada
    async with tenant_session(tenant.id, factory=factory) as session:
        await session.execute(
            update(Contact)
            .where(Contact.id == conversation.contact_id)
            .values(opted_out_at=datetime.now(UTC))
        )
        await session.execute(
            update(SalesOpportunity)
            .where(SalesOpportunity.id == uuid.UUID(opp["id"]))
            .values(stage_id=uuid.UUID(s1), updated_at=old_ts)
        )
    assert await followups.discover_for_tenant(tenant.id, factory=factory) == 0

    # Instagram fuera de ventana de 24 h tampoco se programa
    async with tenant_session(tenant.id, factory=factory) as session:
        await session.execute(
            update(Contact)
            .where(Contact.id == conversation.contact_id)
            .values(opted_out_at=None)
        )
        await session.execute(
            update(ChannelInstance)
            .where(ChannelInstance.id == conversation.channel_instance_id)
            .values(channel=Channel.INSTAGRAM)
        )
    assert await followups.discover_for_tenant(tenant.id, factory=factory) == 0

    # Pausar todo desactiva la regla
    paused = await client.post("/followups/pause-all", headers=owner_headers)
    assert paused.status_code == 200
    assert paused.json()["rules_paused"] == 1
    rules = (await client.get("/followups/rules", headers=owner_headers)).json()
    assert rules[0]["id"] == rule["id"]
    assert rules[0]["is_active"] is False


async def test_followups_timezone_schedule_and_cancel_on_take(client, owner_engine, app_engine):
    # Verifica reprogramación al próximo horario hábil en zona horaria de la empresa
    bh = {"days": {"mon": [["09:00", "18:00"]], "tue": [["09:00", "18:00"]]}}
    # Lunes 2026-12-28 06:00 Caracas (UTC-4 = 10:00 UTC) -> debe moverse a 09:00 Caracas (13:00 UTC)
    early_utc = datetime(2026, 12, 28, 10, 0, tzinfo=UTC)
    nxt = followups.next_allowed_time(
        early_utc,
        bh,
        "America/Caracas",
        respect_business_hours=True,
        window_start="09:00",
        window_end="18:00",
    )
    assert nxt == datetime(2026, 12, 28, 13, 0, tzinfo=UTC)

    # Tomar una conversación desde la bandeja cancela seguimientos pendientes
    tenant, owner = await setup(owner_engine)
    owner_headers = await headers_for(client, owner)
    conversation = await chat(owner_engine, tenant)
    rule = (
        await client.post(
            "/followups/rules",
            json={
                "name": "Seguimiento chat",
                "trigger_type": "conversation_no_reply",
                "delay_minutes": 15,
                "respect_business_hours": False,
                "message_template": "Hola {nombre}",
                "requires_review": False,
            },
            headers=owner_headers,
        )
    ).json()

    factory = async_sessionmaker(app_engine, expire_on_commit=False, class_=AsyncSession)
    async with tenant_session(tenant.id, factory=factory) as session:
        session.add(
            FollowupJob(
                tenant_id=tenant.id,
                rule_id=uuid.UUID(rule["id"]),
                contact_id=conversation.contact_id,
                conversation_id=conversation.id,
                channel="whatsapp",
                trigger_type="conversation_no_reply",
                step_number=1,
                idempotency_key=f"manual:{conversation.id}",
                status="scheduled",
                rendered_body="Hola",
                scheduled_for=datetime.now(UTC) + timedelta(hours=1),
                max_attempts=3,
            )
        )

    taken = await client.post(
        f"/conversations/{conversation.id}/take", headers=owner_headers
    )
    assert taken.status_code == 204
    async with tenant_session(tenant.id, factory=factory) as session:
        job = await session.scalar(
            select(FollowupJob).where(FollowupJob.conversation_id == conversation.id)
        )
        assert job is not None
        assert job.status == "cancelled"
        assert job.cancel_reason == "human_taken"
