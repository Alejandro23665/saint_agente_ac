"""Pruebas del Módulo 04: motor de reglas y acciones."""

import uuid
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.session import tenant_session
from app.models import (
    AuditLog,
    Contact,
    Conversation,
    CRMActivity,
    RuleExecution,
    RuleTimer,
    Tenant,
)
from app.services import rules
from tests.test_auth import create_user
from tests.test_inbox import AGENT, chat, headers_for, setup
from tests.test_inbox import client as client
from tests.test_inbox import jwt_secret as jwt_secret
from tests.test_inbox import queue as queue


def test_tool_registry_blocks_future_unimplemented_tools():
    for future_tool in rules.FUTURE_TOOL_EXTENSION_POINTS:
        with pytest.raises(ValidationError):
            rules.ActionSpec.model_validate({"tool": future_tool, "args": {}})


def test_condition_logic_all_and_any_and_simulation():
    rule = rules.AutomationRule(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        name="Precios o compra",
        is_active=True,
        priority=10,
        trigger_type="intent",
        condition_logic="any",
        conditions=[
            {"type": "intent", "operator": "equals", "value": "price"},
            {"type": "keyword", "operator": "contains", "value": "cotización"},
        ],
        actions=[{"tool": "no_reply", "args": {"reason": "test"}, "requires_confirmation": False}],
        channels=["whatsapp"],
    )
    hit = rules.simulate_rule(
        rule,
        rules.SimulationInput(
            message_text="Quiero una cotización", intent="general", channel="whatsapp"
        ),
    )
    assert hit.matched is True
    assert len(hit.planned_actions) == 1

    wrong_channel = rules.simulate_rule(
        rule,
        rules.SimulationInput(
            message_text="Quiero una cotización", intent="price", channel="instagram"
        ),
    )
    assert wrong_channel.matched is False
    assert wrong_channel.blocked_reason is not None


async def test_price_rule_tags_and_creates_idempotent_task(client, owner_engine, app_engine):
    tenant, owner = await setup(owner_engine)
    _, outsider = await setup(owner_engine)
    agent = await create_user(owner_engine, (tenant, AGENT))
    owner_headers = await headers_for(client, owner)
    agent_headers = await headers_for(client, agent)
    other_headers = await headers_for(client, outsider)

    tag = (
        await client.post("/customers/tags", json={"name": "Interesado"}, headers=owner_headers)
    ).json()

    rule_body = {
        "name": "Consulta de precios",
        "priority": 10,
        "trigger_type": "intent",
        "condition_logic": "all",
        "conditions": [{"type": "intent", "operator": "equals", "value": "price"}],
        "actions": [
            {"tool": "add_tag", "args": {"tag_id": tag["id"]}},
            {"tool": "create_task", "args": {"body": "Enviar lista de precios", "due_days": 1}},
            {"tool": "assign_owner", "args": {"user_id": str(agent.id)}},
        ],
        "channels": ["whatsapp"],
        "max_executions_per_conversation": 2,
    }
    # Agente no puede crear reglas
    assert (await client.post("/rules", json=rule_body, headers=agent_headers)).status_code == 403
    created = await client.post("/rules", json=rule_body, headers=owner_headers)
    assert created.status_code == 201, created.text
    rule_id = created.json()["id"]

    # Aislamiento multiempresa (RLS)
    assert (await client.get(f"/rules/{rule_id}", headers=other_headers)).status_code == 404
    assert (await client.get("/rules", headers=other_headers)).json() == []

    # Simulación no produce efectos reales
    sim = await client.post(
        f"/rules/{rule_id}/simulate",
        json={"intent": "price", "channel": "whatsapp"},
        headers=owner_headers,
    )
    assert sim.status_code == 200
    assert sim.json()["matched"] is True

    conversation = await chat(owner_engine, tenant)
    factory = async_sessionmaker(app_engine, expire_on_commit=False)

    # Ejecutar la regla dos veces con el mismo event_key: idempotente (una sola tarea)
    for _ in range(2):
        async with tenant_session(tenant.id, None, factory=factory) as db:
            t_row = await db.get(Tenant, tenant.id)
            c_row = await db.get(Conversation, conversation.id)
            k_row = await db.get(Contact, conversation.contact_id)
            ctx = rules.EvaluationContext(
                tenant=t_row,
                conversation=c_row,
                contact=k_row,
                channel="whatsapp",
                agent_id=None,
                trigger_event="inbound_message",
                event_key="msg:same-1",
                message_text="¿Cuál es el precio?",
                intent="price",
            )
            await rules.evaluate_and_execute(db, ctx)

    async with AsyncSession(owner_engine) as db:
        tasks = list(
            await db.scalars(
                select(CRMActivity).where(
                    CRMActivity.contact_id == conversation.contact_id,
                    CRMActivity.kind == "task",
                )
            )
        )
        execs = list(
            await db.scalars(select(RuleExecution).where(RuleExecution.rule_id == rule_id))
        )
        audits = set(
            await db.scalars(select(AuditLog.action).where(AuditLog.tenant_id == tenant.id))
        )
    assert len(tasks) == 1
    assert len(execs) == 1
    assert "rules.create" in audits


async def test_human_confirmation_and_cancellable_inactivity_timers(
    client, owner_engine, app_engine
):
    tenant, owner = await setup(owner_engine)
    owner_headers = await headers_for(client, owner)
    conversation = await chat(owner_engine, tenant)

    # Regla que requiere confirmación humana
    confirm_rule = (
        await client.post(
            "/rules",
            json={
                "name": "Nota con confirmación",
                "priority": 5,
                "trigger_type": "keyword",
                "condition_logic": "all",
                "conditions": [{"type": "keyword", "operator": "contains", "value": "reembolso"}],
                "actions": [
                    {
                        "tool": "create_note",
                        "args": {"body": "Cliente solicitó reembolso"},
                        "requires_confirmation": True,
                    }
                ],
            },
            headers=owner_headers,
        )
    ).json()

    # Regla de inactividad
    await client.post(
        "/rules",
        json={
            "name": "Seguimiento por inactividad",
            "priority": 20,
            "trigger_type": "inactivity",
            "inactivity_minutes": 15,
            "conditions": [],
            "actions": [{"tool": "create_note", "args": {"body": "Sin respuesta en 15 min"}}],
        },
        headers=owner_headers,
    )

    factory = async_sessionmaker(app_engine, expire_on_commit=False)
    async with tenant_session(tenant.id, None, factory=factory) as db:
        t_row = await db.get(Tenant, tenant.id)
        c_row = await db.get(Conversation, conversation.id)
        k_row = await db.get(Contact, conversation.contact_id)
        outcome = await rules.evaluate_and_execute(
            db,
            rules.EvaluationContext(
                tenant=t_row,
                conversation=c_row,
                contact=k_row,
                channel="whatsapp",
                agent_id=None,
                trigger_event="inbound_message",
                event_key="msg:reembolso-1",
                message_text="Quiero un reembolso",
            ),
        )
        assert len(outcome.pending_execution_ids) == 1
        pending_id = str(outcome.pending_execution_ids[0])

        # Programar y luego cancelar temporizador de inactividad
        scheduled = await rules.schedule_inactivity_timers(db, tenant.id, c_row, channel="whatsapp")
        assert scheduled == 1
        cancelled = await rules.cancel_inactivity_timers(db, c_row.id, "customer_message")
        assert cancelled == 1

    # Aprobar ejecución pendiente crea la nota
    approved = await client.post(f"/rules/executions/{pending_id}/approve", headers=owner_headers)
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"

    # Contacto con baja no ejecuta reglas
    async with AsyncSession(owner_engine, expire_on_commit=False) as db, db.begin():
        contact = await db.get(Contact, conversation.contact_id)
        contact.opted_out_at = datetime.now(UTC)
    async with tenant_session(tenant.id, None, factory=factory) as db:
        t_row = await db.get(Tenant, tenant.id)
        c_row = await db.get(Conversation, conversation.id)
        k_row = await db.get(Contact, conversation.contact_id)
        blocked_out = await rules.evaluate_and_execute(
            db,
            rules.EvaluationContext(
                tenant=t_row,
                conversation=c_row,
                contact=k_row,
                channel="whatsapp",
                agent_id=None,
                trigger_event="inbound_message",
                event_key="msg:reembolso-2",
                message_text="Quiero un reembolso",
            ),
        )
        assert blocked_out.pending_execution_ids == []
        assert blocked_out.executed_rule_ids == []
        timers = list(
            await db.scalars(select(RuleTimer).where(RuleTimer.conversation_id == conversation.id))
        )
        assert all(timer.status == "cancelled" for timer in timers)
        assert confirm_rule["id"]
