"""Soporte: aislamiento, integridad, estados, auditoría y ausencia de envíos automáticos."""

import json
import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Message, SupportEvent
from app.services import members, support, support_ai
from tests.test_auth import create_user
from tests.test_inbox import AGENT, chat, headers_for, setup
from tests.test_inbox import client as client
from tests.test_inbox import jwt_secret as jwt_secret
from tests.test_inbox import queue as queue


def test_transiciones_y_propuestas():
    support.validate_transition("new", "resolved")
    support.validate_transition("resolved", "closed")
    support.validate_transition("closed", "in_progress")
    with pytest.raises(members.ConflictError):
        support.validate_transition("new", "closed")
    payload = json.dumps(
        dict(
            category="technical",
            summary="Consulta técnica",
            suggested_reply="Consulta la guía.",
            requires_human=False,
        )
    )
    assert support_ai.parse_proposal(payload, has_sources=True, must_escalate=False).suggested_reply
    for sources, escalate in ((False, False), (True, True)):
        proposal = support_ai.parse_proposal(payload, has_sources=sources, must_escalate=escalate)
        assert proposal.requires_human and proposal.suggested_reply is None
    sensitive = json.dumps({**json.loads(payload), "suggested_reply": "Confirmamos el reembolso."})
    assert support_ai.parse_proposal(
        sensitive, has_sources=True, must_escalate=False
    ).requires_human
    assert "andre@example.com" not in support_ai.scrub("Contacto andre@example.com")
    with pytest.raises(ValueError):
        support.TicketCreate(
            contact_id=uuid.uuid4(),
            request_id=uuid.uuid4(),
            subject="   ",
            description="Hola",
        )


async def test_soporte_ciclo_aislamiento_y_mensajes(client, owner_engine, queue):
    tenant, owner = await setup(owner_engine)
    other_tenant, outsider = await setup(owner_engine)
    agent = await create_user(owner_engine, (tenant, AGENT))
    conv = await chat(owner_engine, tenant)
    other_conv = await chat(owner_engine, other_tenant)
    headers = await headers_for(client, owner)
    agent_headers = await headers_for(client, agent)
    outside = await headers_for(client, outsider)
    body = {
        "contact_id": str(conv.contact_id),
        "conversation_id": str(conv.id),
        "subject": "Consulta de soporte",
        "description": "Necesita ayuda",
        "owner_user_id": str(agent.id),
        "request_id": str(uuid.uuid4()),
    }
    assert (
        await client.post(
            "/support",
            json={**body, "conversation_id": str(other_conv.id)},
            headers=agent_headers,
        )
    ).status_code == 422
    assert (
        await client.post(
            "/support",
            json={**body, "owner_user_id": str(owner.id)},
            headers=agent_headers,
        )
    ).status_code == 403
    created = await client.post("/support", json=body, headers=agent_headers)
    assert created.status_code == 201, created.text
    ticket = created.json()
    path = f"/support/{ticket['id']}"
    assert ticket["status"] == "new"
    assert ticket["events"][0]["kind"] == "created"
    repeat = await client.post("/support", json=body, headers=agent_headers)
    assert repeat.json()["id"] == ticket["id"]
    assert (
        await client.post(
            "/support",
            json={**body, "request_id": str(uuid.uuid4())},
            headers=headers,
        )
    ).status_code == 409
    assert (await client.get(path, headers=outside)).status_code == 404
    assert (await client.get("/support", headers=outside)).json()["items"] == []

    assert (
        await client.patch(
            path,
            headers=agent_headers,
            json={
                "owner_user_id": str(owner.id),
                "expected_updated_at": ticket["updated_at"],
            },
        )
    ).status_code == 403
    updated = await client.patch(
        path,
        headers=headers,
        json={
            "priority": "urgent",
            "status": "in_progress",
            "owner_user_id": str(owner.id),
            "expected_updated_at": ticket["updated_at"],
        },
    )
    assert updated.status_code == 200, updated.text
    ticket = updated.json()
    assert ticket["events"][0]["details"]["priority"] == ["normal", "urgent"]
    assert ticket["owner_user_id"] == str(owner.id)
    notes = {"text": "Solo el equipo puede ver esto", "request_id": str(uuid.uuid4())}
    for _ in range(2):
        response = await client.post(path + "/notes", headers=agent_headers, json=notes)
        assert response.status_code == 200, response.text
    assert sum(e["kind"] == "note" for e in response.json()["events"]) == 1
    assert not queue.jobs
    async with AsyncSession(owner_engine) as db:
        assert not await db.scalar(select(Message.id).where(Message.text == notes["text"]))

    reply = {"text": "Estamos revisando tu caso.", "request_id": str(uuid.uuid4())}
    r1 = await client.post(path + "/reply", headers=agent_headers, json=reply)
    r2 = await client.post(path + "/reply", headers=agent_headers, json=reply)
    assert r1.status_code == r2.status_code == 202
    assert r1.json()["message_id"] == r2.json()["message_id"]
    assert r1.json()["queued_now"] and not r2.json()["queued_now"]
    assert len(queue.jobs) == 1  # FakeQueue: jamás se contacta al proveedor.
    assert (await client.post(path + "/notes", headers=outside, json=notes)).status_code == 404
    ticket = (await client.get(path, headers=headers)).json()
    assert (
        await client.patch(
            path,
            headers=headers,
            json={
                "status": "closed",
                "expected_updated_at": ticket["updated_at"],
            },
        )
    ).status_code == 409
    for state in ("resolved", "closed", "in_progress"):
        result = await client.patch(
            path,
            headers=headers,
            json={
                "status": state,
                "expected_updated_at": ticket["updated_at"],
            },
        )
        assert result.status_code == 200, result.text
        ticket = result.json()
        assert ticket["status"] == state
    assert ticket["closed_at"] is None
    listed = (
        await client.get(
            "/support",
            headers=headers,
            params={
                "contact_id": str(conv.contact_id),
                "priority": "urgent",
                "status": "in_progress",
                "q": "Consulta",
            },
        )
    ).json()["items"]
    assert [t["id"] for t in listed] == [ticket["id"]]
    async with AsyncSession(owner_engine) as db:
        history = list(
            await db.scalars(
                select(SupportEvent).where(SupportEvent.ticket_id == uuid.UUID(ticket["id"]))
            )
        )
    assert len([e for e in history if e.kind == "reply"]) == 1


async def test_adjuntos_y_escalacion_sin_proveedor(client, owner_engine, queue, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from app.api import support as support_api
    from app.models import Conversation
    from app.models.enums import ContentType, ConversationMode

    tenant, owner = await setup(owner_engine)
    _, outsider = await setup(owner_engine)
    conv = await chat(owner_engine, tenant, ("Necesito un asesor",))
    other_conv = await chat(owner_engine, tenant, ("Archivo de otro cliente",))
    async with AsyncSession(owner_engine) as db, db.begin():
        first = await db.scalar(select(Message).where(Message.conversation_id == conv.id))
        other = await db.scalar(select(Message).where(Message.conversation_id == other_conv.id))
        for m in (first, other):
            m.content_type = ContentType.IMAGE
            m.image_data = b"\x89PNG\r\n\x1a\n"
            m.image_mime = "image/png"
            m.image_expires_at = datetime.now(UTC) + timedelta(days=1)
        first_id, other_id = first.id, other.id
    headers = await headers_for(client, owner)
    outside = await headers_for(client, outsider)
    t = (
        await client.post(
            "/support",
            headers=headers,
            json={
                "contact_id": str(conv.contact_id),
                "conversation_id": str(conv.id),
                "subject": "Reembolso",
                "description": "Requiere intervención de un asesor",
                "category": "billing",
                "request_id": str(uuid.uuid4()),
            },
        )
    ).json()
    path = f"/support/{t['id']}"
    assert (
        await client.post(
            path + "/attachments",
            headers=headers,
            json={
                "message_id": str(other_id),
                "request_id": str(uuid.uuid4()),
            },
        )
    ).status_code == 422
    assert (
        await client.post(
            path + "/attachments",
            headers=outside,
            json={
                "message_id": str(first_id),
                "request_id": str(uuid.uuid4()),
            },
        )
    ).status_code == 404
    for _ in range(2):
        linked = await client.post(
            path + "/attachments",
            headers=headers,
            json={
                "message_id": str(first_id),
                "request_id": str(uuid.uuid4()),
            },
        )
        assert linked.status_code == 200, linked.text
    assert sum(e["kind"] == "attachment" for e in linked.json()["events"]) == 1
    assert linked.json()["events"][0]["media_available"]
    async with AsyncSession(owner_engine) as db, db.begin():
        first = await db.get(Message, first_id)
        first.image_expires_at = datetime.now(UTC) - timedelta(days=1)
    detail = (await client.get(path, headers=headers)).json()
    assert not next(e for e in detail["events"] if e["kind"] == "attachment")["media_available"]

    monkeypatch.setattr(support_api, "build_llm", lambda settings: None)
    # No se usa ningún proveedor; un asunto sensible se deriva sin proponer confirmaciones.
    suggestion = await client.post(path + "/suggest", headers=headers)
    assert suggestion.status_code == 200, suggestion.text
    assert suggestion.json()["requires_human"]
    assert suggestion.json()["suggested_reply"] is None
    assert (await client.get(path, headers=headers)).json()["status"] == "waiting_team"
    async with AsyncSession(owner_engine) as db:
        stored = await db.get(Conversation, conv.id)
        assert stored.mode == ConversationMode.HUMAN
        assert stored.needs_followup
    assert not queue.jobs
