"""Clasificación, memoria y control de comunicaciones con PostgreSQL y un modelo simulado."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.db.session import tenant_session
from app.integrations.llm import LLMError
from app.models import Contact, Conversation, HandoffEvent, LLMRun, Tenant
from app.models.enums import ConversationMode, HandoffReason, LLMRunStatus
from app.services import conversation_intelligence as intelligence
from app.services import conversation_signals as signals
from app.services.agents import ensure_active_agent
from app.services.bot_reply import ReplyOutcome
from app.services.outbound import Senders, SendOutcome, queue_text, send_queued_message
from app.workers import ingest
from tests import test_bot_reply
from tests.test_ai_reply import FakeLLM, answer
from tests.test_inbound_media import Analysis, Download, run
from tests.test_message_ingest import upsert, voice_note

chat = test_bot_reply.chat
factory = test_bot_reply.factory

AI_RESULT = json.dumps({
    "intent": "price",
    "intent_confidence": 0.92,
    "sentiment": "negative",
    "sentiment_confidence": 0.78,
    "summary": "El cliente necesita cotizar una cafetera industrial.",
    "needs": ["Cafetera industrial"],
    "open_questions": ["Precio con envío"],
    "opportunities": ["Puede interesarle un modelo de mayor capacidad"],
    "escalation_signals": ["Pidió una cotización urgente"],
})


@pytest.mark.parametrize(("message", "opted_out"), [
    ("STOP", True), ("No me envíen más mensajes, por favor", True),
    ("No deseo recibir más mensajes", True), ("Quiero volver a recibir mensajes", False),
    ("Me dijeron que enviara STOP, ¿para qué sirve?", None),
    ("No quiero recibir más mensajes de mi operador, ¿puedes ayudar?", None),
])
def test_solo_una_instruccion_explicita_cambia_la_preferencia(message, opted_out) -> None:
    assert signals.communication_choice(message) is opted_out


async def due(chat):
    async with tenant_session(chat.tenant_id, factory=chat.factory) as session:
        await session.execute(
            update(Conversation).values(analysis_due_at=datetime.now(UTC) - timedelta(seconds=1))
        )


async def analyze(chat, llm):
    conversation = await chat.conversation_id()
    await due(chat)
    return await intelligence.analyze_due(
        conversation, chat.tenant_id, llm, model="test", factory=chat.factory
    )


async def test_worker_clasifica_una_conversacion_humana_y_mide_consumo(chat) -> None:
    await chat.receive(upsert("M1", text="¿Cuánto cuesta una cafetera industrial?"))
    await chat.age(16)
    await due(chat)
    async with tenant_session(chat.tenant_id, factory=chat.factory) as session:
        await session.execute(update(Conversation).values(mode=ConversationMode.HUMAN))

    class Panel(test_bot_reply.FakeQueue):
        async def publish(self, channel, payload):
            assert str(chat.tenant_id) in channel
            assert "conversation.changed" in payload

    llm = FakeLLM(text=AI_RESULT)
    result = await ingest.reply_to_conversation(
        {"factory": chat.factory, "redis": Panel(), "llm": llm},
        str(await chat.conversation_id()), str(chat.tenant_id),
    )
    assert result == ReplyOutcome.NOT_BOT
    assert len(llm.calls) == 1 and await analyze(chat, llm) is False
    async with tenant_session(chat.tenant_id, factory=chat.factory) as session:
        conversation = await session.scalar(select(Conversation))
        assert conversation.mode == ConversationMode.HUMAN
        assert conversation.intelligence["intent"] == "price"
        assert conversation.intelligence["sentiment_confidence"] == 0.78
        assert conversation.intelligence["open_questions"] == ["Precio con envío"]
        assert conversation.intelligence["opportunities"]
        usage = await session.scalar(select(LLMRun))
        assert (usage.purpose, usage.status, usage.input_tokens) == (
            "conversation_analysis", LLMRunStatus.OK, 120,
        )


async def test_memoria_progresa_y_recupera_contenido_antiguo(chat) -> None:
    await chat.receive(upsert("old", text="La cafetera industrial requiere enchufe trifásico."))
    for index in range(34):
        await chat.receive(upsert(f"m{index}", text=f"Mensaje de seguimiento {index}"))
    analyzer = FakeLLM(text=AI_RESULT)
    assert await analyze(chat, analyzer)
    assert await analyze(chat, analyzer)
    assert not await analyze(chat, analyzer)
    first, second = [json.loads(call["messages"][0]["content"]) for call in analyzer.calls]
    assert len(first["mensajes"]) == intelligence.BATCH
    assert second["memoria_previa"]["needs"] == ["Cafetera industrial"]

    await chat.receive(upsert("last", text="¿Me recuerdas lo de la cafetera?"))
    await chat.age(20)
    llm = FakeLLM()
    assert (await answer(chat, llm)).outcome == ReplyOutcome.REPLIED
    call = llm.calls[0]
    assert "enchufe trifásico" in call["messages"][0]["content"]
    assert "Preguntas pendientes: Precio con envío" in call["messages"][0]["content"]
    assert "Fecha y hora local" in call["system"]


async def test_reintenta_salida_invalida_sin_atascar_el_cursor(chat) -> None:
    await chat.receive(upsert("m1", text="¿Hay café?"))
    llm = FakeLLM(fail=LLMError("detalle del proveedor"))
    assert not await analyze(chat, llm)
    assert await analyze(chat, FakeLLM(text=AI_RESULT))
    async with tenant_session(chat.tenant_id, factory=chat.factory) as session:
        codes = list(await session.scalars(select(LLMRun.error).order_by(LLMRun.created_at)))
        assert codes == ["analysis_unavailable", None]


async def test_baja_en_audio_impide_envios_posteriores_y_alta_explicita(chat) -> None:
    event = await chat.receive(voice_note())
    await run(chat, event.media_message_id, Download(), Analysis("No me envíen más mensajes"))
    await chat.receive(upsert("next", text="¿Cuánto cuesta una cafetera?"))
    await chat.age(20)
    llm = FakeLLM()
    assert (await answer(chat, llm)).outcome == ReplyOutcome.NOT_BOT
    assert await analyze(chat, llm)
    conversation_id = await chat.conversation_id()
    async with tenant_session(chat.tenant_id, factory=chat.factory) as session:
        contact = await session.scalar(select(Contact))
        assert contact.opted_out_at
        row = await session.scalar(select(Conversation))
        assert row.intelligence["intent"] == "opt_out"
        queued = await queue_text(session, conversation_id, "Respuesta programada")
    stopped = await send_queued_message(
        queued, chat.tenant_id, Senders(), factory=chat.factory,
    )
    assert (stopped.outcome, stopped.error) == (SendOutcome.FAILED, signals.OPTOUT_NOTICE)
    assert not llm.calls
    await chat.receive(upsert("start", text="START"))
    await chat.receive(upsert("price", text="¿Cuánto cuesta una cafetera?"))
    await chat.age(20)
    assert (await answer(chat, llm)).outcome == ReplyOutcome.REPLIED


async def test_ignora_avisos_automatizados_con_evidencia_y_respeta_solicitud_humana(chat) -> None:
    await chat.receive(upsert(
        "bot", text="Mensaje automático: elige una opción. No respondas a este mensaje.",
    ))
    await chat.age(20)
    llm = FakeLLM()
    assert (await answer(chat, llm)).outcome == ReplyOutcome.NOTHING
    assert not llm.calls
    await chat.receive(upsert("human", text="Quiero hablar con un asesor"))
    await chat.age(20)
    assert (await answer(chat, llm)).outcome == ReplyOutcome.HANDOFF
    assert not llm.calls
    async with tenant_session(chat.tenant_id, factory=chat.factory) as session:
        handoff = await session.scalar(select(HandoffEvent))
        assert handoff.reason == HandoffReason.CUSTOMER_REQUEST


async def test_categoria_desactivada_no_se_aplica(chat) -> None:
    await chat.receive(upsert("m1", text="¿Cuánto vale?"))
    async with tenant_session(chat.tenant_id, factory=chat.factory) as session:
        tenant = await session.get(Tenant, chat.tenant_id)
        tenant.intent_categories = {"general": "Información"}
    assert await analyze(chat, FakeLLM(text=AI_RESULT))
    async with tenant_session(chat.tenant_id, factory=chat.factory) as session:
        conversation = await session.scalar(select(Conversation))
        assert conversation.intelligence["intent"] == "unknown"
        assert conversation.intelligence["intent_confidence"] is None


async def test_worker_clasifica_un_motivo_personalizado(chat) -> None:
    custom_id = "custom_0123456789abcdef0123456789abcdef"
    example = "¿Pueden mostrarme cómo funciona?"
    description = "El cliente pide ver el producto en acción."
    await chat.receive(upsert("m1", text=example))
    async with tenant_session(chat.tenant_id, factory=chat.factory) as session:
        agent = await ensure_active_agent(session, chat.tenant_id)
        agent.intent_categories = {
            custom_id: {
                "label": "Demostración", "description": description,
                "example": example, "enabled": True, "removed": False,
            },
        }
    llm = FakeLLM(text=json.dumps({**json.loads(AI_RESULT), "intent": custom_id}))
    assert await analyze(chat, llm)
    model_input = json.loads(llm.calls[0]["messages"][0]["content"])
    assert model_input["categorias"][custom_id] == "Demostración"
    assert model_input["criterios_personalizados"][custom_id] == {
        "descripcion": description, "ejemplo": example,
    }
    async with tenant_session(chat.tenant_id, factory=chat.factory) as session:
        conversation = await session.scalar(select(Conversation))
        assert conversation.intelligence["intent"] == custom_id
        assert conversation.intelligence["intent_label"] == "Demostración"
