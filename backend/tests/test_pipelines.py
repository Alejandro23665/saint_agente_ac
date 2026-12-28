"""Pruebas de Fase 2 Módulo 01: embudos de ventas, etapas, oportunidades e historial."""

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.session import tenant_session
from app.models import AuditLog, SalesOpportunity
from app.services import pipelines
from tests.test_auth import create_user
from tests.test_inbox import AGENT, chat, headers_for, setup
from tests.test_inbox import client as client
from tests.test_inbox import jwt_secret as jwt_secret
from tests.test_inbox import queue as queue


async def test_pipelines_crud_permissions_rls_and_opportunity_lifecycle(
    client, owner_engine, app_engine
):
    tenant, owner = await setup(owner_engine)
    _, outsider = await setup(owner_engine)
    agent = await create_user(owner_engine, (tenant, AGENT))
    owner_headers = await headers_for(client, owner)
    agent_headers = await headers_for(client, agent)
    other_headers = await headers_for(client, outsider)

    # Agente no puede crear embudos
    assert (
        await client.post("/pipelines", json={"name": "Ventas B2B"}, headers=agent_headers)
    ).status_code == 403

    created_pipe = await client.post(
        "/pipelines",
        json={"name": "Ventas principales", "description": "Embudo general"},
        headers=owner_headers,
    )
    assert created_pipe.status_code == 201, created_pipe.text
    pipe = created_pipe.json()
    assert len(pipe["stages"]) == 4
    s1, s2 = pipe["stages"][0]["id"], pipe["stages"][1]["id"]

    # Aislamiento RLS
    assert (await client.get("/pipelines", headers=other_headers)).json() == []

    # Crear oportunidad desde una conversación (permitido para asesores/agentes)
    conversation = await chat(owner_engine, tenant)
    opp_resp = await client.post(
        "/pipelines/opportunities",
        json={
            "pipeline_id": pipe["id"],
            "stage_id": s1,
            "contact_id": str(conversation.contact_id),
            "conversation_id": str(conversation.id),
            "title": "Pedido mayorista panadería",
            "interest_item": "Pack 50 panes",
            "estimated_value": "250.00",
            "currency": "USD",
            "owner_user_id": str(agent.id),
            "origin": "whatsapp",
        },
        headers=agent_headers,
    )
    assert opp_resp.status_code == 201, opp_resp.text
    opp = opp_resp.json()
    opp_id = opp["id"]
    assert opp["status"] == "open"
    assert len(opp["events"]) == 1

    # Otro negocio no puede ver la oportunidad
    assert (
        await client.get(f"/pipelines/opportunities/{opp_id}", headers=other_headers)
    ).status_code == 404

    # Mover de etapa registra evento
    moved = await client.patch(
        f"/pipelines/opportunities/{opp_id}",
        json={"stage_id": s2, "note": "Cliente pidió propuesta"},
        headers=agent_headers,
    )
    assert moved.status_code == 200
    assert moved.json()["stage_id"] == s2
    assert any(ev["event_type"] == "stage_changed" for ev in moved.json()["events"])

    # Marcar como perdida exige motivo
    missing_reason = await client.patch(
        f"/pipelines/opportunities/{opp_id}",
        json={"status": "lost"},
        headers=agent_headers,
    )
    assert missing_reason.status_code == 422

    # Marcar como ganada registra cierre comercial sin confirmar pago
    won = await client.patch(
        f"/pipelines/opportunities/{opp_id}",
        json={"status": "won", "close_reason": "Aprobó cotización"},
        headers=agent_headers,
    )
    assert won.status_code == 200
    assert won.json()["status"] == "won"
    assert won.json()["closed_at"] is not None

    # Filtros por estado, responsable y conversación
    filtered = await client.get(
        "/pipelines/opportunities",
        params={
            "pipeline_id": pipe["id"],
            "status": "won",
            "owner_user_id": str(agent.id),
            "conversation_id": str(conversation.id),
        },
        headers=owner_headers,
    )
    assert [item["id"] for item in filtered.json()] == [opp_id]

    # Automatización idempotente (dos llamadas con misma clave crean 1 sola oportunidad)
    factory = async_sessionmaker(app_engine, expire_on_commit=False)
    for _ in range(2):
        async with tenant_session(tenant.id, None, factory=factory) as db:
            await pipelines.upsert_automated_opportunity(
                db,
                tenant_id=tenant.id,
                pipeline_id=pipelines.uuid.UUID(pipe["id"]),
                stage_id=pipelines.uuid.UUID(s1),
                contact_id=conversation.contact_id,
                conversation_id=conversation.id,
                title="Oportunidad automática",
                estimated_value=Decimal("99.50"),
                idempotency_key="rule:demo:conv:1",
                source="rule",
            )
    async with tenant_session(tenant.id, None, factory=factory) as db:
        moved_auto = await pipelines.move_automated_opportunity(
            db,
            tenant_id=tenant.id,
            contact_id=conversation.contact_id,
            stage_id=pipelines.uuid.UUID(s2),
            source="rule",
        )
        assert moved_auto is not None
        assert str(moved_auto.stage_id) == s2

    async with AsyncSession(owner_engine) as db:
        all_opps = list(
            await db.scalars(
                select(SalesOpportunity).where(SalesOpportunity.tenant_id == tenant.id)
            )
        )
        audits = set(
            await db.scalars(select(AuditLog.action).where(AuditLog.tenant_id == tenant.id))
        )
    assert len(all_opps) == 2
    assert {
        "pipelines.create",
        "opportunities.create",
        "opportunities.update",
        "opportunities.auto.create",
        "opportunities.auto.move",
    } <= audits
