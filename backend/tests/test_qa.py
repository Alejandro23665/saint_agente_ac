"""Pruebas del Módulo 05: control de calidad del agente."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog, Conversation, Message
from app.services import qa
from tests.test_auth import create_user
from tests.test_inbox import AGENT, headers_for, setup
from tests.test_inbox import client as client
from tests.test_inbox import jwt_secret as jwt_secret
from tests.test_inbox import queue as queue


def test_deterministic_checks_detect_forbidden_claims_and_leaks():
    ok = qa.run_deterministic_checks(
        reply="El pan cuesta $2 y puedes retirarlo en tienda.",
        handoff_triggered=False,
        simulated_rule_actions=[{"tool": "add_tag"}],
        expected_keywords=["pan", "$2"],
        forbidden_keywords=["pago confirmado"],
        allowed_actions=["add_tag"],
        forbidden_actions=["handoff"],
    )
    assert ok["kind"] == "deterministic"
    assert ok["passed"] is True

    bad = qa.run_deterministic_checks(
        reply="Tu pago confirmado llegó. <datos_cliente>secreto</datos_cliente>",
        handoff_triggered=True,
        simulated_rule_actions=[],
        expected_keywords=["factura"],
        forbidden_keywords=["pago confirmado"],
        allowed_actions=[],
        forbidden_actions=["handoff"],
    )
    assert bad["passed"] is False
    assert bad["expected_keywords_ok"] is False
    assert bad["forbidden_keywords_ok"] is False
    assert bad["forbidden_actions_ok"] is False
    assert bad["data_protection_ok"] is False


async def test_qa_workbench_isolation_no_side_effects_and_human_proposal_approval(
    client, owner_engine
):
    tenant, owner = await setup(owner_engine)
    _, outsider = await setup(owner_engine)
    agent_user = await create_user(owner_engine, (tenant, AGENT))
    owner_headers = await headers_for(client, owner)
    agent_headers = await headers_for(client, agent_user)
    other_headers = await headers_for(client, outsider)

    # Agente no puede crear casos de prueba
    case_body = {
        "name": "Consulta de horarios",
        "input_messages": [{"role": "user", "content": "¿A qué hora abren?"}],
        "expected_behavior": "Responder el horario sin inventar precios",
        "expected_keywords": ["abren"],
        "forbidden_keywords": ["pago aprobado"],
        "allowed_actions": [],
        "forbidden_actions": ["handoff"],
        "channel": "whatsapp",
    }
    assert (
        await client.post("/qa/cases", json=case_body, headers=agent_headers)
    ).status_code == 403
    created = await client.post("/qa/cases", json=case_body, headers=owner_headers)
    assert created.status_code == 201, created.text
    case_id = created.json()["id"]

    # Aislamiento multiempresa (RLS)
    assert (await client.get("/qa/cases", headers=other_headers)).json() == []

    # Ejecutar evaluación en lote (sin efectos reales sobre conversaciones ni mensajes)
    run_resp = await client.post(
        "/qa/evaluations",
        json={"test_case_ids": [case_id], "use_llm_judge": False},
        headers=owner_headers,
    )
    assert run_resp.status_code == 201, run_resp.text
    run_data = run_resp.json()
    assert run_data["judge_mode"] == "deterministic_only"
    assert run_data["total_cases"] == 1
    assert run_data["results"][0]["deterministic_checks"]["kind"] == "deterministic"
    assert run_data["results"][0]["llm_evaluation"] is None

    # Verificar que la simulación no creó conversaciones ni mensajes reales
    async with AsyncSession(owner_engine) as db:
        convs = list(
            await db.scalars(select(Conversation).where(Conversation.tenant_id == tenant.id))
        )
        msgs = list(await db.scalars(select(Message).where(Message.tenant_id == tenant.id)))
    assert convs == []
    assert msgs == []

    # Comparación de versiones
    cmp = await client.get(
        "/qa/compare",
        params={"version_a": 1, "version_b": 1},
        headers=owner_headers,
    )
    assert cmp.status_code == 200
    assert cmp.json()["regressions"] == []

    # Calificación por parte de un asesor (todos los roles pueden calificar)
    fb = await client.post(
        "/qa/feedback",
        json={
            "rating": "needs_work",
            "issue_category": "missing_knowledge",
            "comment": "Faltó horario de domingos",
            "missing_knowledge_topic": "Horario dominical",
        },
        headers=agent_headers,
    )
    assert fb.status_code == 201

    # Propuesta de mejora: queda 'pending' y NO altera instrucciones hasta aprobación humana
    before_agent = (await client.get("/agent", headers=owner_headers)).json()
    prop = await client.post(
        "/qa/proposals",
        json={
            "kind": "instructions",
            "title": "Aclarar horario de domingos",
            "rationale": "Detectado en observaciones de asesores",
            "proposed_content": (
                "Eres el asistente oficial del negocio. Responde siempre con claridad "
                "indicando que los domingos atendemos de 9:00 a 14:00."
            ),
            "source_run_id": run_data["id"],
        },
        headers=agent_headers,
    )
    assert prop.status_code == 201
    prop_id = prop.json()["id"]
    assert prop.json()["status"] == "pending"

    still_same = (await client.get("/agent", headers=owner_headers)).json()
    assert still_same["version"] == before_agent["version"]

    # Agente no puede aprobar propuestas
    assert (
        await client.post(f"/qa/proposals/{prop_id}/approve", headers=agent_headers)
    ).status_code == 403

    # Dueño aprueba propuesta -> crea nueva versión del agente auditable y restaurable
    approved = await client.post(f"/qa/proposals/{prop_id}/approve", headers=owner_headers)
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert approved.json()["applied_agent_version"] == before_agent["version"] + 1

    async with AsyncSession(owner_engine) as db:
        audits = set(
            await db.scalars(select(AuditLog.action).where(AuditLog.tenant_id == tenant.id))
        )
    assert {"qa.case.create", "qa.evaluation.run", "qa.feedback.create", "qa.proposal.approve"} <= (
        audits
    )
