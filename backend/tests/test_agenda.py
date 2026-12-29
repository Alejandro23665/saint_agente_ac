"""Pruebas de agenda sin proveedores externos ni envíos de mensajes."""

import asyncio
import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.db.session import tenant_session
from app.models import Appointment, Conversation, Tenant
from app.services import agenda, agenda_ai, members
from tests.test_auth import create_user
from tests.test_inbox import AGENT, chat, headers_for, setup
from tests.test_inbox import client as client
from tests.test_inbox import jwt_secret as jwt_secret
from tests.test_inbox import queue as queue


def settings(**kwargs):
    return agenda.SettingsInput(
        enabled=True,
        ai_booking=True,
        ai_auto_confirm=False,
        days={day: [["09:00", "17:00"]] for day in agenda.hours.DAYS},
        min_notice_minutes=0,
        max_days=30,
        **kwargs,
    )


def test_slots_and_exceptions():
    now = datetime(2026, 12, 28, 12, tzinfo=UTC)
    cfg = settings(exceptions={"2026-12-30": [], "2026-12-31": [["12:00", "13:00"]]})
    slots = agenda.slot_candidates(cfg, "America/Caracas", date(2026, 12, 29), 30, 15, now)
    assert slots[0].starts_at == datetime(2026, 12, 29, 13, tzinfo=UTC)
    assert slots[-1].starts_at == datetime(2026, 12, 29, 20, 15, tzinfo=UTC)
    assert not agenda.slot_candidates(cfg, "America/Caracas", date(2026, 12, 30), 30, 15, now)
    assert len(agenda.slot_candidates(cfg, "America/Caracas", date(2026, 12, 31), 30, 15, now)) == 2
    assert not agenda.slot_candidates(cfg, "America/Caracas", date(2027, 3, 1), 30, 0, now)
    cfg.min_notice_minutes = 120
    today = agenda.slot_candidates(cfg, "America/Caracas", date(2026, 12, 28), 30, 0, now)
    assert today[0].starts_at == now + timedelta(hours=2)


def test_zone_and_transitions():
    zone = ZoneInfo("America/New_York")
    assert agenda.wall_utc(datetime(2027, 3, 14, 2, 30), zone) is None
    assert agenda.wall_utc(datetime(2027, 11, 7, 1, 30), zone) is None
    assert agenda.wall_utc(datetime(2027, 11, 7, 3, 30), zone) == datetime(
        2027, 11, 7, 8, 30, tzinfo=UTC
    )
    now = datetime.now(UTC)
    future = now + timedelta(hours=1)
    agenda.validate_transition("requested", "confirmed", future, now)
    agenda.validate_transition("confirmed", "cancelled", future, now)
    with pytest.raises(members.ConflictError):
        agenda.validate_transition("confirmed", "no_show", future, now)
    with pytest.raises(members.ConflictError):
        agenda.validate_transition("cancelled", "confirmed", future, now)
    assert not agenda.overlaps(now, future, future, future + timedelta(hours=1))
    assert agenda.overlaps(now, future, future - timedelta(minutes=1), future)
    assert agenda_ai.confirmation(" RESERVAR 1234aBcD ") == "1234abcd"
    assert agenda_ai.confirmation("sí, reservar 1234abcd") is None
    assert agenda_ai.guard_free_text("Tu cita confirmada.") != "Tu cita confirmada."


def test_invalid_settings():
    cfg = settings(exceptions={"2026-12-30": [["10:00", "11:00"], ["10:30", "12:00"]]})
    with pytest.raises(members.InvalidInputError):
        agenda.normalize_settings(cfg)
    cfg.exceptions = {"not-a-date": []}
    with pytest.raises(members.InvalidInputError):
        agenda.normalize_settings(cfg)
    cfg.exceptions = {}
    cfg.days["mon"] = [["9:00", "17:00"]]
    with pytest.raises(members.InvalidInputError):
        agenda.normalize_settings(cfg)


async def _configure(client, headers):
    assert (
        await client.put("/appointments/settings", headers=headers, json=settings().model_dump())
    ).status_code == 200
    response = await client.post(
        "/appointments/services",
        headers=headers,
        json={
            "name": "Consulta",
            "duration_minutes": 30,
            "buffer_minutes": 15,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_agenda_api_permissions_history_and_ai(client, owner_engine, app_engine, queue):
    tenant, owner = await setup(owner_engine)
    foreign, outside = await setup(owner_engine)
    advisor = await create_user(owner_engine, (tenant, AGENT))
    conv = await chat(owner_engine, tenant)
    foreign_conv = await chat(owner_engine, foreign)
    owner_h = await headers_for(client, owner)
    advisor_h = await headers_for(client, advisor)
    outside_h = await headers_for(client, outside)
    assert (
        await client.put("/appointments/settings", headers=advisor_h, json=settings().model_dump())
    ).status_code == 403
    service = await _configure(client, owner_h)
    tomorrow = (datetime.now(ZoneInfo(tenant.timezone)) + timedelta(days=1)).date()
    params = dict(service_id=service["id"], day=tomorrow.isoformat())
    slots = (await client.get("/appointments/slots", params=params, headers=advisor_h)).json()
    assert slots
    body = dict(
        contact_id=str(conv.contact_id),
        conversation_id=str(conv.id),
        service_id=service["id"],
        starts_at=slots[0]["starts_at"],
        request_id=str(uuid.uuid4()),
    )
    wrong = {**body, "conversation_id": str(foreign_conv.id)}
    assert (await client.post("/appointments", json=wrong, headers=advisor_h)).status_code == 422
    assert (
        await client.get("/appointments/slots", params=params, headers=outside_h)
    ).status_code == 404
    created = await client.post("/appointments", json=body, headers=advisor_h)
    assert created.status_code == 201, created.text
    item = created.json()
    assert item["status"] == "confirmed"
    assert len(item["events"]) == 1
    assert (await client.post("/appointments", json=body, headers=advisor_h)).json()["id"] == item[
        "id"
    ]
    assert (
        await client.post(
            "/appointments", json={**body, "request_id": str(uuid.uuid4())}, headers=advisor_h
        )
    ).status_code == 409
    path = f"/appointments/{item['id']}"
    assert (await client.get(path, headers=outside_h)).status_code == 404
    assert (await client.get("/appointments", headers=outside_h)).json()["items"] == []
    remaining = (await client.get("/appointments/slots", params=params, headers=advisor_h)).json()
    assert slots[0] not in remaining and slots[1] not in remaining and slots[2] not in remaining
    moved = await client.put(
        path + "/schedule",
        headers=advisor_h,
        json={
            "service_id": service["id"],
            "starts_at": remaining[0]["starts_at"],
            "expected_updated_at": item["updated_at"],
        },
    )
    assert moved.status_code == 200, moved.text
    cancel = await client.put(
        path + "/status",
        headers=advisor_h,
        json={
            "status": "cancelled",
            "expected_updated_at": moved.json()["updated_at"],
        },
    )
    assert cancel.status_code == 200, cancel.text
    assert len(cancel.json()["events"]) == 3

    # Herramienta real de reserva sin LLM externo: exige un código emitido al chat.
    factory = async_sessionmaker(app_engine, expire_on_commit=False)
    async with tenant_session(tenant.id, factory=factory) as db:
        t = await db.get(Tenant, tenant.id)
        c = await db.get(Conversation, conv.id)
        offer = await agenda_ai.execute(
            db,
            t,
            c,
            agenda_ai.SLOTS,
            {
                "servicio": "Consulta",
                "fecha": tomorrow.isoformat(),
            },
            "¿Hay horarios?",
        )
        assert "RESERVAR" in offer
        code = next(iter(c.agenda_offer["options"]))
        refused = await agenda_ai.execute(db, t, c, agenda_ai.BOOK, {}, "Sí")
        assert "código" in refused
        assert (
            await db.scalars(select(Appointment).where(Appointment.status == "requested"))
        ).all() == []
        answer = await agenda_ai.execute(db, t, c, agenda_ai.BOOK, {}, f"RESERVAR {code}")
        assert "pendiente de confirmación" in answer
        assert (
            len(
                (
                    await db.scalars(select(Appointment).where(Appointment.status == "requested"))
                ).all()
            )
            == 1
        )
        assert c.needs_followup
        await agenda_ai.execute(db, t, c, agenda_ai.BOOK, {}, f"RESERVAR {code}")
        assert (
            len(
                (
                    await db.scalars(select(Appointment).where(Appointment.status == "requested"))
                ).all()
            )
            == 1
        )
    assert not queue.jobs


async def test_simultaneous_bookings(client, owner_engine):
    tenant, owner = await setup(owner_engine)
    a = await chat(owner_engine, tenant)
    b = await chat(owner_engine, tenant)
    h = await headers_for(client, owner)
    service = await _configure(client, h)
    tomorrow = (datetime.now(ZoneInfo(tenant.timezone)) + timedelta(days=1)).date()
    start = (
        await client.get(
            "/appointments/slots",
            headers=h,
            params={
                "service_id": service["id"],
                "day": tomorrow.isoformat(),
            },
        )
    ).json()[0]["starts_at"]
    factory = async_sessionmaker(owner_engine, expire_on_commit=False)
    role = owner_engine.dialect.identifier_preparer.quote_identifier(get_settings().app_db_user)

    async def book(conv):
        try:
            # Dos conexiones reales, con RLS del rol de aplicación, no el pool unitario de la API.
            async with tenant_session(tenant.id, factory=factory) as db:
                await db.execute(text(f"SET LOCAL ROLE {role}"))
                t = await db.get(Tenant, tenant.id)
                body = agenda.AppointmentCreate(
                    contact_id=conv.contact_id,
                    conversation_id=conv.id,
                    service_id=service["id"],
                    starts_at=start,
                    request_id=uuid.uuid4(),
                )
                await agenda.create(db, t, body, user_id=owner.id)
            return True
        except members.ConflictError:
            return False

    assert sorted(await asyncio.gather(book(a), book(b))) == [False, True]
    async with AsyncSession(owner_engine) as db:
        assert (
            len(
                (
                    await db.scalars(select(Appointment).where(Appointment.tenant_id == tenant.id))
                ).all()
            )
            == 1
        )


async def test_bot_offers_then_confirms_without_sending(client, owner_engine, app_engine):
    from app.integrations.llm import LLMReply
    from app.models import Message
    from app.models.enums import ContentType, MessageDirection, MessageStatus, SenderType
    from app.services.bot_reply import ReplyOutcome, answer_conversation

    tenant, owner = await setup(owner_engine)
    conv = await chat(owner_engine, tenant, ("Quiero una consulta mañana",))
    h = await headers_for(client, owner)
    await _configure(client, h)
    cfg = settings()
    cfg.ai_auto_confirm = True
    assert (
        await client.put("/appointments/settings", headers=h, json=cfg.model_dump())
    ).status_code == 200
    tomorrow = (datetime.now(ZoneInfo(tenant.timezone)) + timedelta(days=1)).date()
    factory = async_sessionmaker(app_engine, expire_on_commit=False)

    class Stub:
        async def reply(self, **kw):
            assert agenda_ai.SLOTS in {tool["name"] for tool in kw["tools"]}
            return LLMReply(
                "Cita confirmada (texto no fiable)",
                "test",
                1,
                1,
                0,
                1,
                "tool_use",
                agenda_ai.SLOTS,
                {"servicio": "Consulta", "fecha": tomorrow.isoformat()},
            )

    result = await answer_conversation(
        conv.id, tenant.id, llm=Stub(), debounce_seconds=0, factory=factory
    )
    assert result.outcome == ReplyOutcome.REPLIED
    async with tenant_session(tenant.id, factory=factory) as db:
        notice = await db.get(Message, result.message_id)
        assert "RESERVAR" in notice.text and "Cita confirmada" not in notice.text
        assert notice.status == MessageStatus.QUEUED
        c = await db.get(Conversation, conv.id)
        code = next(iter(c.agenda_offer["options"]))
        assert (await db.scalars(select(Appointment))).all() == []
        now = datetime.now(UTC) - timedelta(seconds=20)
        db.add(
            Message(
                tenant_id=tenant.id,
                conversation_id=c.id,
                channel_instance_id=c.channel_instance_id,
                direction=MessageDirection.INBOUND,
                sender_type=SenderType.CONTACT,
                content_type=ContentType.TEXT,
                text=f"RESERVAR {code}",
                status=MessageStatus.RECEIVED,
                created_at=now,
            )
        )
        c.last_inbound_at = c.last_message_at = now
    # El código se procesa sin pedir otra respuesta al LLM.
    result = await answer_conversation(conv.id, tenant.id, debounce_seconds=0, factory=factory)
    assert result.outcome == ReplyOutcome.REPLIED
    async with tenant_session(tenant.id, factory=factory) as db:
        a = (await db.scalars(select(Appointment))).one()
        outgoing = await db.get(Message, result.message_id)
        assert a.status == "confirmed"
        assert outgoing.status == MessageStatus.QUEUED and outgoing.text.startswith(
            "Cita confirmada:"
        )
