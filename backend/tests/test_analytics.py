"""Pruebas de Fase 2 Módulo 07: Analíticas comerciales con RLS y trazabilidad."""

from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db.session import tenant_session
from app.models.enums import MessageDirection, MessageStatus, SenderType
from app.models.message import Message
from tests.test_auth import create_user
from tests.test_inbox import AGENT, chat, headers_for, setup
from tests.test_inbox import client as client
from tests.test_inbox import jwt_secret as jwt_secret
from tests.test_inbox import queue as queue


async def test_commercial_analytics_metrics_rls_and_validation(client, owner_engine, app_engine):
    tenant, owner = await setup(owner_engine)
    _, outsider = await setup(owner_engine)
    agent = await create_user(owner_engine, (tenant, AGENT))
    await create_user(owner_engine, (tenant, AGENT), active=False)

    owner_headers = await headers_for(client, owner)
    outsider_headers = await headers_for(client, outsider)

    # 1) Validación de rango inválido
    bad_range = await client.get(
        "/analytics/commercial",
        params={"date_from": "2026-12-30", "date_to": "2026-12-01"},
        headers=owner_headers,
    )
    assert bad_range.status_code == 422

    # 2) Crear embudo, oportunidad, mover etapa y cerrar ganada
    pipe_resp = await client.post(
        "/pipelines",
        json={"name": "Embudo Principal"},
        headers=owner_headers,
    )
    assert pipe_resp.status_code == 201, pipe_resp.text
    pipe = pipe_resp.json()
    s1, s2 = pipe["stages"][0]["id"], pipe["stages"][1]["id"]

    conversation = await chat(owner_engine, tenant, texts=())
    opp_resp = await client.post(
        "/pipelines/opportunities",
        json={
            "pipeline_id": pipe["id"],
            "stage_id": s1,
            "contact_id": str(conversation.contact_id),
            "conversation_id": str(conversation.id),
            "title": "Compra corporativa",
            "estimated_value": "450.00",
            "currency": "USD",
            "owner_user_id": str(agent.id),
            "origin": "whatsapp",
        },
        headers=owner_headers,
    )
    assert opp_resp.status_code == 201, opp_resp.text
    opp = opp_resp.json()

    move_resp = await client.patch(
        f"/pipelines/opportunities/{opp['id']}",
        json={"stage_id": s2},
        headers=owner_headers,
    )
    assert move_resp.status_code == 200

    won_resp = await client.patch(
        f"/pipelines/opportunities/{opp['id']}",
        json={"status": "won", "close_reason": "Aprobó propuesta"},
        headers=owner_headers,
    )
    assert won_resp.status_code == 200

    # 3) Registrar mensajes inbound y outbound para primera respuesta (30 s)
    now = datetime.now(UTC)
    factory = async_sessionmaker(app_engine, expire_on_commit=False)
    async with tenant_session(tenant.id, owner.id, factory=factory) as db:
        db.add_all(
            [
                Message(
                    tenant_id=tenant.id,
                    conversation_id=conversation.id,
                    channel_instance_id=conversation.channel_instance_id,
                    direction=MessageDirection.INBOUND,
                    sender_type=SenderType.CONTACT,
                    text="Hola, quiero cotizar",
                    status=MessageStatus.RECEIVED,
                    created_at=now - timedelta(seconds=60),
                    updated_at=now - timedelta(seconds=60),
                ),
                Message(
                    tenant_id=tenant.id,
                    conversation_id=conversation.id,
                    channel_instance_id=conversation.channel_instance_id,
                    direction=MessageDirection.OUTBOUND,
                    sender_type=SenderType.BOT,
                    text="Con gusto te ayudo",
                    status=MessageStatus.SENT,
                    created_at=now - timedelta(seconds=30),
                    updated_at=now - timedelta(seconds=30),
                ),
            ]
        )

    # 4) Consultar reporte del negocio dueño
    rep_resp = await client.get("/analytics/commercial", headers=owner_headers)
    assert rep_resp.status_code == 200, rep_resp.text
    data = rep_resp.json()
    assert {entry["id"] for entry in data["filters_meta"]["owners"]} == {
        str(owner.id),
        str(agent.id),
    }

    assert data["opportunities"]["created_in_period"] == 1
    assert data["opportunities"]["won_in_period"] == 1
    assert data["opportunities"]["open_total_current"] == 0
    assert data["opportunities"]["estimated_won_value_by_currency"] == [
        {"currency": "USD", "amount": 450.0, "is_estimated": True}
    ]
    assert "no representa ingresos reales" in data["opportunities"]["disclaimer"].lower()

    # Embudo sin duplicar oportunidades por etapa
    assert data["funnel"]["pipeline_id"] == pipe["id"]
    stages = {s["stage_id"]: s for s in data["funnel"]["stages"]}
    assert stages[s1]["entered_count"] == 1
    assert stages[s2]["entered_count"] == 1
    assert stages[s2]["conversion_from_previous_pct"] == 100.0

    # Primera respuesta calculada (30s)
    assert data["response_time"]["conversations_with_inbound"] == 1
    assert data["response_time"]["conversations_replied"] == 1
    assert data["response_time"]["avg_first_response_seconds"] == 30.0
    assert data["response_time"]["avg_bot_response_seconds"] == 30.0

    # Campañas: transparencia de atribución
    assert data["campaigns"]["attribution_available"] is False
    assert "no disponible" in data["campaigns"]["attribution_note"].lower()

    # 5) Aislamiento RLS: otra empresa ve todo en cero
    other_resp = await client.get("/analytics/commercial", headers=outsider_headers)
    assert other_resp.status_code == 200
    other_data = other_resp.json()
    assert {entry["id"] for entry in other_data["filters_meta"]["owners"]} == {str(outsider.id)}
    assert other_data["opportunities"]["created_in_period"] == 0
    assert other_data["response_time"]["conversations_with_inbound"] == 0
    assert other_data["funnel"]["stages"] == []
