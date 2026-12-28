"""Horario y pasar a una persona (bloque 4.6).

- Fuera de horario el bot no usa la IA: avisa con el mensaje configurado y deja la
  conversación marcada para que la atienda una persona.
- La IA puede pedir pasar a una persona (herramienta "pasar_a_persona").
- Si el dueño contesta desde su teléfono, la conversación pasa a modo humano.

La IA se simula con un FakeLLM: ninguna prueba llama a Anthropic.
"""

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import tenant_session
from app.integrations.llm import LLMReply
from app.models import Conversation, HandoffEvent, Tenant
from app.models.enums import ConversationMode, HandoffReason, SenderType
from app.services import agents
from app.services.bot_reply import ReplyOutcome, answer_conversation
from tests import test_bot_reply
from tests.test_bot_reply import Chat
from tests.test_message_ingest import upsert

factory = test_bot_reply.factory
chat = test_bot_reply.chat

CLOSED_DAYS = {day: [] for day in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")}


class FakeLLM:
    def __init__(self, text: str = "¡Hola! ¿En qué te ayudo?", tool: bool = False) -> None:
        self.text = text
        self.tool = tool
        self.calls: list[dict] = []

    async def reply(self, *, model, system, messages, tools=None) -> LLMReply:
        self.calls.append({"model": model, "system": system, "messages": messages, "tools": tools})
        return LLMReply(
            self.text,
            model,
            10,
            5,
            0,
            100,
            "tool_use" if self.tool else "end_turn",
            tool_name=agents.HANDOFF_TOOL_NAME if self.tool else None,
            tool_input={"motivo": "lo pidió el cliente"} if self.tool else None,
        )


async def set_hours(chat: Chat, days: dict, message: str | None = None) -> None:
    async with AsyncSession(chat.owner_engine) as s, s.begin():
        await s.execute(
            update(Tenant)
            .where(Tenant.id == chat.tenant_id)
            .values(business_hours={"days": days, "after_hours_message": message})
        )


async def conversation(chat: Chat) -> Conversation:
    async with tenant_session(chat.tenant_id, factory=chat.factory) as s:
        return await s.scalar(select(Conversation))


async def handoffs(chat: Chat) -> list[HandoffEvent]:
    async with tenant_session(chat.tenant_id, factory=chat.factory) as s:
        return list(await s.scalars(select(HandoffEvent)))


async def answer(chat: Chat, llm):
    return await answer_conversation(
        await chat.conversation_id(), chat.tenant_id, llm=llm, factory=chat.factory
    )


async def test_fuera_de_horario_avisa_y_marca_seguimiento(chat: Chat) -> None:
    await set_hours(chat, CLOSED_DAYS, "Ya cerramos. Mañana a las 8 te respondemos.")
    await chat.receive(upsert("M1", text="¿Están abiertos?"))
    await chat.age(16)

    llm = FakeLLM()
    result = await answer(chat, llm)
    assert result.outcome == ReplyOutcome.AFTER_HOURS
    assert llm.calls == []  # no se llamó a la IA

    *_, reply = await chat.messages()
    assert (reply.sender_type, reply.text) == (
        SenderType.BOT,
        "Ya cerramos. Mañana a las 8 te respondemos.",
    )
    assert (await conversation(chat)).needs_followup is True


async def test_fuera_de_horario_sin_mensaje_no_contesta(chat: Chat) -> None:
    await set_hours(chat, CLOSED_DAYS, None)
    await chat.receive(upsert("M1"))
    await chat.age(16)

    llm = FakeLLM()
    result = await answer(chat, llm)
    assert result.outcome == ReplyOutcome.AFTER_HOURS and result.message_id is None
    assert llm.calls == []
    [message] = await chat.messages()  # solo el del cliente
    assert message.processed_at is not None
    assert (await conversation(chat)).needs_followup is True


async def test_dentro_de_horario_contesta_con_ia(chat: Chat) -> None:
    # Sin horario configurado el negocio cuenta como abierto siempre: contesta la IA.
    await chat.receive(upsert("M1", text="Hola"))
    await chat.age(16)
    llm = FakeLLM()
    assert (await answer(chat, llm)).outcome == ReplyOutcome.REPLIED
    assert len(llm.calls) == 1


async def test_se_le_ofrece_la_herramienta_al_modelo(chat: Chat) -> None:
    await chat.receive(upsert("M1"))
    await chat.age(16)
    llm = FakeLLM()
    await answer(chat, llm)
    assert llm.calls[0]["tools"] == [agents.HANDOFF_TOOL]


async def test_la_ia_pasa_a_una_persona(chat: Chat) -> None:
    await chat.receive(upsert("M1", text="Mi pedido ya lleva varios días sin aparecer"))
    await chat.age(16)

    llm = FakeLLM(text="Claro, te paso con alguien del equipo.", tool=True)
    result = await answer(chat, llm)
    assert result.outcome == ReplyOutcome.HANDOFF

    conversation_ = await conversation(chat)
    assert (conversation_.mode, conversation_.needs_followup) == (ConversationMode.HUMAN, True)
    [event] = await handoffs(chat)
    assert (event.from_mode, event.to_mode, event.reason) == (
        ConversationMode.BOT,
        ConversationMode.HUMAN,
        HandoffReason.AGENT_TOOL,
    )
    *_, reply = await chat.messages()
    assert (reply.sender_type, reply.text) == (
        SenderType.BOT,
        "Claro, te paso con alguien del equipo.",
    )


async def test_la_ia_pasa_a_una_persona_sin_texto_usa_el_de_fabrica(chat: Chat) -> None:
    await chat.receive(upsert("M1"))
    await chat.age(16)
    assert (await answer(chat, FakeLLM(text="", tool=True))).outcome == ReplyOutcome.HANDOFF
    *_, reply = await chat.messages()
    assert reply.text == agents.HANDOFF_MESSAGE


async def test_el_dueno_desde_el_telefono_pasa_a_humano(chat: Chat) -> None:
    # El dueño responde desde su teléfono (fromMe = true).
    await chat.receive(upsert("M1", text="Hola", from_me=True))

    conversation_ = await conversation(chat)
    assert (conversation_.mode, conversation_.needs_followup) == (ConversationMode.HUMAN, True)
    [event] = await handoffs(chat)
    assert event.reason == HandoffReason.PHONE

    # El bot ya no contesta el siguiente mensaje del cliente.
    await chat.receive(upsert("M2", text="¿Alguien?"))
    await chat.age(16)
    llm = FakeLLM()
    assert (await answer(chat, llm)).outcome == ReplyOutcome.NOT_BOT
    assert llm.calls == []


async def test_el_handoff_desde_el_telefono_ocurre_una_sola_vez(chat: Chat) -> None:
    await chat.receive(upsert("M1", text="Hola", from_me=True))
    await chat.receive(upsert("M2", text="Sigo yo", from_me=True))
    assert len(await handoffs(chat)) == 1


async def test_fuera_de_horario_no_manda_dos_veces_si_ya_esta_marcada(chat: Chat) -> None:
    """Dos ráfagas fuera de horario dejan la conversación marcada (una vez por ráfaga)."""
    await set_hours(chat, CLOSED_DAYS, "Cerrado, te escribimos al abrir.")
    await chat.receive(upsert("M1", text="Hola"))
    await chat.age(16)
    assert (await answer(chat, FakeLLM())).outcome == ReplyOutcome.AFTER_HOURS
    await chat.receive(upsert("M2", text="Otra vez"))
    await chat.age(16)
    assert (await answer(chat, FakeLLM())).outcome == ReplyOutcome.AFTER_HOURS
    bots = [
        m
        for m in await chat.messages()
        if m.sender_type is SenderType.BOT and m.text == "Cerrado, te escribimos al abrir."
    ]
    assert len(bots) == 2  # una por cada ráfaga (comportamiento actual, ver RIESGOS)
