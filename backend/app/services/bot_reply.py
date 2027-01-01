"""Responder a un cliente: esperar a que termine de escribir y contestar.

Los clientes de WhatsApp suelen mandar varios mensajes seguidos ("Hola" / "¿tienen
pan?" / "¿a qué hora abren?"). Si el bot contestara cada uno por separado, respondería
tres veces y a medias. Por eso espera (debounce): cuando llega un mensaje se programa
una respuesta para dentro de 15 s; si antes llega otro, la espera vuelve a empezar.
Pasados 15 s sin mensajes nuevos, el bot lee todos los pendientes juntos y contesta una
sola vez.

La respuesta la escribe el modelo de IA (bloque 4.3) con el agente del negocio
(services/agents). Si mientras la IA escribe el cliente manda otro mensaje, esa
respuesta se descarta (llm_runs.status = discarded) y se vuelve a esperar, para
contestar todo junto. Sin clave de Anthropic el bot responde con un eco (bloque 4.2).

Los mensajes pendientes son los entrantes del cliente con processed_at vacío. Al
contestar se marcan como atendidos.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.db.session import SessionFactory, tenant_session
from app.integrations.embeddings import Embedder
from app.integrations.llm import LLMClient, LLMError, LLMReply
from app.models import (
    CatalogItem,
    ChannelInstance,
    Contact,
    Conversation,
    HandoffEvent,
    LLMRun,
    Message,
    Tenant,
)
from app.models.enums import (
    Channel,
    ContentType,
    ConversationMode,
    ConversationStatus,
    HandoffReason,
    LLMRunStatus,
    MessageDirection,
    SenderType,
    TranscriptionStatus,
)
from app.services import (
    agenda_ai,
    agents,
    catalog,
    conversation_intelligence,
    conversation_signals,
    crm,
    hours,
    inbound_media,
    knowledge,
    rules,
    subscription,
    usage,
)
from app.services.outbound import queue_text

logger = logging.getLogger(__name__)

# Segundos sin mensajes nuevos antes de contestar.
DEBOUNCE_SECONDS = conversation_signals.DEBOUNCE_SECONDS
# Si el cliente no para de escribir, se contesta igual pasado este tiempo.
MAX_WAIT_SECONDS = 120
# Mensajes más viejos que esto no se contestan (por ejemplo, tras días apagado).
MAX_AGE = timedelta(hours=1)
# Si la IA falla un momento (Anthropic saturado, sin internet), se reintenta en 30 s.
ERROR_RETRY_SECONDS = 30
MAX_ERROR_LENGTH = 500

# Cómo se muestra en el eco lo que no es texto.
PLACEHOLDERS: dict[ContentType, str] = {
    ContentType.AUDIO: "[nota de voz]",
    ContentType.IMAGE: "[foto]",
    ContentType.VIDEO: "[video]",
    ContentType.DOCUMENT: "[documento]",
    ContentType.STICKER: "[sticker]",
    ContentType.LOCATION: "[ubicación]",
}


class ReplyOutcome(StrEnum):
    REPLIED = "replied"  # se encoló una respuesta
    WAIT = "wait"  # el cliente sigue escribiendo: volver a mirar en wait_seconds
    ERROR = "error"  # la IA falló un momento: volver a intentar en wait_seconds
    FAILED = "failed"  # la IA no puede contestar (por ejemplo, clave inválida)
    NOTHING = "nothing"  # no había mensajes pendientes
    SKIPPED = "skipped"  # otro worker está contestando esta conversación
    NOT_BOT = "not_bot"  # la conversación la atiende una persona, o no se contesta
    AFTER_HOURS = "after_hours"  # el negocio está cerrado: se avisó y queda por atender
    HANDOFF = "handoff"  # la IA pidió pasar la conversación a una persona


@dataclass(frozen=True)
class ReplyResult:
    outcome: ReplyOutcome
    message_id: uuid.UUID | None = None  # la respuesta encolada (enviarla tras el commit)
    wait_seconds: float = 0
    error: str | None = None


def echo_text(messages: list[Message]) -> str:
    """Eco del bloque 4.2: repite lo que dijo el cliente, en un solo mensaje."""
    lines = []
    for message in messages:
        placeholder = PLACEHOLDERS.get(message.content_type)
        if message.text and placeholder:
            lines.append(f"{placeholder} {message.text}")
        else:
            lines.append(message.text or placeholder or "[mensaje]")
    return "Recibí:\n" + "\n".join(lines)


def allowed_phones() -> set[str]:
    """Teléfonos a los que el bot puede contestar (BOT_TEST_PHONES). Vacío = a todos."""
    raw = get_settings().bot_test_phones
    return {"+" + "".join(ch for ch in p if ch.isdigit()) for p in raw.split(",") if p.strip()}


def allowed_instagram() -> set[str]:
    """Clientes de Instagram a los que el bot puede contestar. Vacío = a todos.

    Se comparan con el @usuario (sin @) o con el id de cliente que manda Instagram.
    """
    raw = get_settings().bot_test_instagram
    return {p.strip().lstrip("@").lower() for p in raw.split(",") if p.strip()}


async def answer_conversation(
    conversation_id: uuid.UUID,
    tenant_id: uuid.UUID,
    *,
    llm: LLMClient | None = None,
    embedder: Embedder | None = None,
    debounce_seconds: float = DEBOUNCE_SECONDS,
    max_wait_seconds: float = MAX_WAIT_SECONDS,
    factory: async_sessionmaker[AsyncSession] = SessionFactory,
) -> ReplyResult:
    """Si el cliente ya terminó de escribir, encola una respuesta. Lo llama el worker.

    Con llm la respuesta la escribe la IA; sin llm (no hay clave) es un eco. Con embedder
    el bot busca en el conocimiento del negocio y se lo pasa a la IA (RAG, bloque 4.5).
    """
    # 1) ¿Hay que contestar ya? Se mira con la conversación bloqueada, y se confirma
    #    ANTES de llamar a la IA: no se tiene una transacción abierta mientras responde.
    async with tenant_session(tenant_id, factory=factory) as session:
        check = await _ready_to_answer(session, conversation_id, debounce_seconds, max_wait_seconds)
        if isinstance(check, ReplyResult):
            return check
        pending_ids, fresh = check
        conversation = await session.get(Conversation, conversation_id)
        tenant = await session.get(Tenant, tenant_id)
        agent = await agents.ensure_active_agent(session, tenant_id)
        if not agent.is_active:
            await _mark_processed(session, pending_ids)
            return ReplyResult(ReplyOutcome.NOT_BOT)
        open_now = hours.is_open(tenant.business_hours, tenant.timezone, datetime.now(UTC))
        after_hours = (tenant.business_hours or {}).get("after_hours_message")
        if any(
            message.media_event_id is not None
            and message.transcription_status in inbound_media.BUSY
            for message in fresh
        ):
            return ReplyResult(ReplyOutcome.WAIT, wait_seconds=inbound_media.REPLY_WAIT_SECONDS)
        if any(
            conversation_signals.requests_human(conversation_signals.customer_words(message))
            for message in fresh
        ):
            _handoff(
                session,
                conversation,
                HandoffReason.CUSTOMER_REQUEST,
                note="El cliente solicitó atención humana.",
            )
            acknowledgement = agents.HANDOFF_MESSAGE if open_now else after_hours
            reply_id = None
            if acknowledgement:
                reply_id = await queue_text(
                    session, conversation_id, acknowledgement, sender_type=SenderType.BOT
                )
            await _mark_processed(session, pending_ids)
            return ReplyResult(ReplyOutcome.HANDOFF, reply_id)
        # Cancelar temporizadores de inactividad previos porque llegó actividad del cliente.
        await rules.cancel_inactivity_timers(session, conversation_id, "customer_message")
        contact = await session.get(Contact, conversation.contact_id)
        instance = await session.get(ChannelInstance, conversation.channel_instance_id)
        channel_name = instance.channel.value if instance else Channel.WHATSAPP.value
        agent_for_rules = agent
        rule_ctx = await rules.build_inbound_context(
            session,
            tenant=tenant,
            conversation=conversation,
            contact=contact,
            channel=channel_name,
            agent_id=agent_for_rules.id,
            fresh=fresh,
            business_open=open_now,
        )
        rule_outcome = await rules.evaluate_and_execute(session, rule_ctx)
        if rule_outcome.handoff_triggered:
            await _mark_processed(session, pending_ids)
            return ReplyResult(ReplyOutcome.HANDOFF, rule_outcome.reply_message_id)
        if rule_outcome.suppress_ai_reply:
            if rule_outcome.reply_message_id is not None:
                await rules.schedule_inactivity_timers(
                    session, tenant_id, conversation, channel=channel_name
                )
            await _mark_processed(session, pending_ids)
            return ReplyResult(
                ReplyOutcome.REPLIED if rule_outcome.reply_message_id else ReplyOutcome.NOTHING,
                rule_outcome.reply_message_id,
            )
        # Horario (bloque 4.6): fuera de horario el bot no contesta con la IA; avisa al
        # cliente con el mensaje configurado y deja la conversación marcada para una persona.
        if not open_now:
            conversation.needs_followup = True
            reply_id = None
            if after_hours:
                reply_id = await queue_text(
                    session, conversation_id, after_hours, sender_type=SenderType.BOT
                )
            await _mark_processed(session, pending_ids)
            logger.info("Conversación %s: fuera de horario", conversation_id)
            return ReplyResult(ReplyOutcome.AFTER_HOURS, reply_id)
        attachment_failed = any(
            message.transcription_status == TranscriptionStatus.FAILED for message in fresh
        )
        receipt = any(
            message.content_type == ContentType.IMAGE
            and (message.transcript or "").lstrip().upper().startswith("COMPROBANTE:")
            for message in fresh
        )
        if attachment_failed or receipt:
            conversation.needs_followup = True
            reply_text = (
                "No pude leer uno de los archivos que enviaste. Reenvíalo o escribe aquí "
                "la información para que podamos ayudarte."
                if attachment_failed
                else "Recibí la imagen del comprobante. El equipo debe verificar el pago."
            )
            reply_id = await queue_text(
                session, conversation_id, reply_text, sender_type=SenderType.BOT
            )
            await _mark_processed(session, pending_ids)
            return ReplyResult(ReplyOutcome.REPLIED, reply_id)
        # Un código exacto ya es la confirmación del cliente. Se resuelve sin otra
        # llamada a IA, con las comprobaciones de conversación y suscripción vigentes.
        last_customer_text = (
            (fresh[-1].text or "") if fresh[-1].content_type == ContentType.TEXT else ""
        )
        if agenda_ai.confirmation(last_customer_text):
            answer = await agenda_ai.execute(
                session, tenant, conversation, agenda_ai.BOOK, {}, last_customer_text
            )
            reply_id = await queue_text(
                session, conversation_id, answer, sender_type=SenderType.BOT
            )
            await rules.schedule_inactivity_timers(
                session, tenant_id, conversation, channel=channel_name
            )
            await _mark_processed(session, pending_ids)
            return ReplyResult(ReplyOutcome.REPLIED, reply_id)
        if llm is None:
            if any(message.transcription_status == TranscriptionStatus.DONE for message in fresh):
                conversation.needs_followup = True
                await _mark_processed(session, pending_ids)
                return ReplyResult(ReplyOutcome.HANDOFF)
            reply_id = await queue_text(
                session, conversation_id, echo_text(fresh), sender_type=SenderType.BOT
            )
            await _mark_processed(session, pending_ids)
            return ReplyResult(ReplyOutcome.REPLIED, reply_id)
        agent_id, agent_version = agent.id, agent.current_version
        model, agent_prompt = agent.model, agent.system_prompt
        agent_name, agent_tone = agent.name, agent.tone
        agent_emojis, agent_rules = agent.use_emojis, agent.rules
        if rule_outcome.knowledge_instruction:
            agent_rules = (
                f"{agent_rules}\n{rule_outcome.knowledge_instruction}"
                if agent_rules
                else rule_outcome.knowledge_instruction
            )
        agent_handoff = agents.handoff_instructions_of(agent.handoff_rules)
        business_context = agents.render_business_context(tenant)
        catalog_items = list(
            await session.scalars(
                select(CatalogItem)
                .where(CatalogItem.tenant_id == tenant_id, CatalogItem.agent_id == agent.id)
                .order_by(CatalogItem.is_active.desc(), CatalogItem.name.asc())
                .limit(120)
            )
        )
        catalog_context = catalog.render_catalog_context(catalog_items)
        customer_context = await crm.agent_context(session, conversation)
        tools = agents.build_tools(agent)
        agenda_enabled = await agenda_ai.enabled(session, tenant_id)
        agenda_instruction = agenda_ai.instruction(agenda_enabled, tenant.timezone)
        if agenda_enabled:
            tools = [*tools, *agenda_ai.TOOLS]
        history = await agents.build_history(session, conversation_id)
        question = "\n".join(agents.message_content(message) for message in fresh)[-24_000:]
        memory = await conversation_intelligence.relevant_memory(
            session,
            conversation,
            agents.message_content(fresh[-1]),
        )
        # Lo que salga del negocio después de este momento hace inútil la respuesta.
        snapshot_at = await session.scalar(select(func.clock_timestamp()))
        if not history or history[-1]["role"] != "user":
            # Alguien del negocio ya contestó después de estos mensajes.
            await _mark_processed(session, pending_ids)
            return ReplyResult(ReplyOutcome.NOTHING)
    if memory:
        history[0]["content"] = (
            f"Contexto anterior de la conversación, sujeto a confirmación:\n{memory}"
            f"\n\nMensajes:\n{history[0]['content']}"
        )

    # 2) Se busca el conocimiento del negocio (RAG) y la IA escribe la respuesta.
    try:
        chunks = await knowledge.retrieve(
            tenant_id, question, embedder=embedder, agent_id=agent_id, factory=factory
        )
    except Exception:  # noqa: BLE001 — un fallo en RAG jamás debe dejar al cliente sin respuesta
        logger.warning("Conversación %s: error buscando conocimiento (RAG)", conversation_id)
        chunks = []
    system = agents.build_system(
        agent_prompt,
        chunks,
        name=agent_name,
        tone=agent_tone,
        use_emojis=agent_emojis,
        rules=agent_rules,
        handoff_instructions=agent_handoff,
        business_context=business_context,
        catalog_context=catalog_context,
        customer_context=customer_context,
    )
    system += "\n\n" + agenda_instruction
    reply: LLMReply | None = None
    try:
        reply = await llm.reply(model=model, system=system, messages=history, tools=tools)
        failure = None
        # Un tool_use puede venir sin texto (el modelo solo llamó a la herramienta).
        if not reply.text and reply.tool_name is None:
            failure = LLMError(f"Respuesta vacía (stop_reason={reply.stop_reason})", permanent=True)
    except LLMError as exc:
        failure = exc

    # 3) Guardar. Si mientras tanto el cliente escribió otra cosa, esta respuesta ya no
    #    sirve: se descarta y se vuelve a esperar los 15 s para contestar todo junto.
    async with tenant_session(tenant_id, factory=factory) as session:
        conversation, contact, tenant = (
            await session.execute(
                select(Conversation, Contact, Tenant)
                .join(Contact, Contact.id == Conversation.contact_id)
                .join(Tenant, Tenant.id == Conversation.tenant_id)
                .where(Conversation.id == conversation_id)
                .with_for_update(of=Conversation)
            )
        ).one()
        # ¿Alguien del negocio contestó mientras la IA escribía (desde su teléfono)?
        answered = await session.scalar(
            select(func.count())
            .select_from(Message)
            .where(
                Message.conversation_id == conversation_id,
                Message.direction == MessageDirection.OUTBOUND,
                Message.created_at > snapshot_at,
            )
        )
        newer = await session.scalar(
            select(func.count())
            .select_from(Message)
            .where(
                Message.conversation_id == conversation_id,
                Message.direction == MessageDirection.INBOUND,
                Message.processed_at.is_(None),
                Message.id.not_in(pending_ids),
            )
        )
        run = LLMRun(
            tenant_id=tenant_id,
            conversation_id=conversation_id,
            agent_id=agent_id,
            agent_version=agent_version,
            model=reply.model if reply else model,
            input_tokens=reply.input_tokens if reply else 0,
            output_tokens=reply.output_tokens if reply else 0,
            cached_tokens=reply.cached_tokens if reply else 0,
            latency_ms=reply.latency_ms if reply else None,
            status=LLMRunStatus.OK,
        )
        session.add(run)
        # Los tokens se pagan aunque la respuesta se descarte: se cuentan todos.
        await usage.record(
            session,
            tenant_id,
            llm_input_tokens=run.input_tokens,
            llm_output_tokens=run.output_tokens,
        )

        if (
            not _bot_answers(tenant, conversation, contact)
            or not await subscription.can_bot_answer(session, tenant)
            or answered
        ):
            # La conversación pasó a una persona, ya le contestaron, o mientras la IA
            # escribía bloquearon al contacto, venció la suscripción o desactivaron el negocio.
            run.status = LLMRunStatus.DISCARDED
            await _mark_processed(session, pending_ids)
            return ReplyResult(ReplyOutcome.NOT_BOT if not answered else ReplyOutcome.NOTHING)

        current_agent = await agents.ensure_active_agent(session, tenant_id)
        if not current_agent.is_active:
            run.status = LLMRunStatus.DISCARDED
            await _mark_processed(session, pending_ids)
            return ReplyResult(ReplyOutcome.NOT_BOT)
        if current_agent.id != agent_id:
            run.status = LLMRunStatus.DISCARDED
            return ReplyResult(ReplyOutcome.WAIT, wait_seconds=0.5)

        if newer:
            run.status = LLMRunStatus.DISCARDED
            logger.info("Conversación %s: respuesta descartada, llegaron mensajes", conversation_id)
            return ReplyResult(ReplyOutcome.WAIT, wait_seconds=debounce_seconds)

        # La confirmación escrita y las herramientas de agenda se resuelven con datos
        # reales bajo la misma transacción que registra la respuesta. Nunca usar texto
        # inventado por el modelo como comprobante de la reserva.
        agenda_tool = (
            reply.tool_name if reply is not None and reply.tool_name in agenda_ai.NAMES else None
        )
        if failure is None and agenda_tool:
            answer = await agenda_ai.execute(
                session,
                tenant,
                conversation,
                agenda_tool,
                reply.tool_input or {},
                last_customer_text,
            )
            await session.flush()
            reply_id = await queue_text(
                session, conversation_id, answer, sender_type=SenderType.BOT
            )
            await session.execute(
                update(Message).where(Message.id == reply_id).values(llm_run_id=run.id)
            )
            await rules.schedule_inactivity_timers(
                session, tenant_id, conversation, channel=channel_name
            )
            await _mark_processed(session, pending_ids)
            return ReplyResult(ReplyOutcome.REPLIED, reply_id)

        if reply is not None and reply.tool_name == agents.HANDOFF_TOOL_NAME:
            # La IA pidió pasar la conversación a una persona (bloque 4.6): el bot se
            # aparta, guarda el motivo en handoff_events.note y avisa al cliente.
            raw_reason = (reply.tool_input or {}).get("motivo")
            note = str(raw_reason).strip()[:300] if raw_reason else None
            _handoff(session, conversation, HandoffReason.AGENT_TOOL, note=note)
            await session.flush()
            reply_id = await queue_text(
                session,
                conversation_id,
                reply.text or agents.HANDOFF_MESSAGE,
                sender_type=SenderType.BOT,
            )
            await session.execute(
                update(Message).where(Message.id == reply_id).values(llm_run_id=run.id)
            )
            await _mark_processed(session, pending_ids)
            logger.info("Conversación %s: la IA pasó a una persona", conversation_id)
            return ReplyResult(ReplyOutcome.HANDOFF, reply_id)

        if failure is not None:
            run.status = LLMRunStatus.ERROR
            run.error = str(failure)[:MAX_ERROR_LENGTH]
            logger.error("Conversación %s: la IA falló: %s", conversation_id, failure)
            if failure.permanent:
                # Reintentar no lo arregla (clave mal puesta, etc.): no se contesta.
                await _mark_processed(session, pending_ids)
                return ReplyResult(ReplyOutcome.FAILED, error=str(failure))
            return ReplyResult(
                ReplyOutcome.ERROR, error=str(failure), wait_seconds=ERROR_RETRY_SECONDS
            )

        await session.flush()
        reply_id = await queue_text(
            session,
            conversation_id,
            agenda_ai.guard_free_text(reply.text),
            sender_type=SenderType.BOT,
        )
        await session.execute(
            update(Message).where(Message.id == reply_id).values(llm_run_id=run.id)
        )
        await rules.schedule_inactivity_timers(
            session, tenant_id, conversation, channel=channel_name
        )
        await _mark_processed(session, pending_ids)
        logger.info(
            "Conversación %s: %s mensajes contestados por la IA (%s tokens, %s fragmentos)",
            conversation_id,
            len(pending_ids),
            reply.input_tokens + reply.output_tokens,
            len(chunks),
        )
        return ReplyResult(ReplyOutcome.REPLIED, reply_id)


async def _ready_to_answer(
    session: AsyncSession,
    conversation_id: uuid.UUID,
    debounce_seconds: float,
    max_wait_seconds: float,
) -> ReplyResult | tuple[list[uuid.UUID], list[Message]]:
    """Devuelve (ids pendientes, mensajes a contestar) o el motivo para no contestar ya."""
    # La conversación bloqueada: dos workers nunca contestan a la vez el mismo chat.
    row = (
        await session.execute(
            select(Conversation, Contact, Tenant)
            .join(Contact, Contact.id == Conversation.contact_id)
            .join(Tenant, Tenant.id == Conversation.tenant_id)
            .where(Conversation.id == conversation_id)
            .with_for_update(of=Conversation, skip_locked=True)
        )
    ).first()
    if row is None:
        return ReplyResult(ReplyOutcome.SKIPPED)
    conversation, contact, tenant = row

    pending = list(
        await session.scalars(
            select(Message)
            .where(
                Message.conversation_id == conversation_id,
                Message.direction == MessageDirection.INBOUND,
                Message.processed_at.is_(None),
            )
            .order_by(Message.created_at, Message.id)
        )
    )
    if not pending:
        return ReplyResult(ReplyOutcome.NOTHING)
    pending_ids = [m.id for m in pending]

    if not _bot_answers(tenant, conversation, contact) or not await subscription.can_bot_answer(
        session, tenant
    ):
        # Lo atiende una persona (o es un grupo, el contacto está bloqueado, venció la demo/pago,
        # el negocio está desactivado o el teléfono no está en la lista de prueba):
        # se dan por vistos para que el bot no los conteste después.
        await _mark_processed(session, pending_ids)
        return ReplyResult(ReplyOutcome.NOT_BOT)

    now = await session.scalar(select(func.clock_timestamp()))
    fresh = [m for m in pending if now - m.created_at <= MAX_AGE]
    if not fresh:
        await _mark_processed(session, pending_ids)
        return ReplyResult(ReplyOutcome.NOTHING)

    since_last = (now - fresh[-1].created_at).total_seconds()
    since_first = (now - fresh[0].created_at).total_seconds()
    if since_last < debounce_seconds and since_first < max_wait_seconds:
        wait = min(debounce_seconds - since_last, max_wait_seconds - since_first)
        return ReplyResult(ReplyOutcome.WAIT, wait_seconds=max(wait, 0.5))
    fresh = [message for message in fresh if not conversation_signals.suppresses_reply(message)]
    if not fresh:
        await _mark_processed(session, pending_ids)
        return ReplyResult(ReplyOutcome.NOTHING)
    return pending_ids, fresh


def _bot_answers(tenant: Tenant, conversation: Conversation, contact: Contact) -> bool:
    if not tenant.is_active or tenant.deleted_at is not None:
        return False  # negocio desactivado: lo que ya estaba en cola no se contesta
    if contact.blocked or contact.opted_out_at is not None:
        return False  # el negocio bloqueó a este contacto
    if conversation.status != ConversationStatus.OPEN:
        return False
    if conversation.mode != ConversationMode.BOT:
        return False
    if contact.is_group:
        return False  # en grupos el bot no contesta (por ahora)
    if contact.channel == Channel.INSTAGRAM:
        # Instagram no tiene teléfono: se filtra por @usuario o id de cliente.
        allowed = allowed_instagram()
        if not allowed:
            return True
        handle = (contact.display_name or "").lstrip("@").lower()
        return contact.external_id in allowed or handle in allowed
    phones = allowed_phones()
    return not phones or contact.phone_e164 in phones


async def _mark_processed(session: AsyncSession, message_ids: list[uuid.UUID]) -> None:
    await session.execute(
        update(Message).where(Message.id.in_(message_ids)).values(processed_at=func.now())
    )


def _handoff(
    session: AsyncSession,
    conversation: Conversation,
    reason: HandoffReason,
    *,
    note: str | None = None,
) -> None:
    """Pasa la conversación a modo humano y deja constancia del cambio (bloque 4.6)."""
    conversation.needs_followup = True
    if conversation.mode is ConversationMode.HUMAN:
        return  # ya la atiende una persona: no hace falta otro evento
    session.add(
        HandoffEvent(
            tenant_id=conversation.tenant_id,
            conversation_id=conversation.id,
            from_mode=conversation.mode,
            to_mode=ConversationMode.HUMAN,
            reason=reason,
            note=note,
        )
    )
    conversation.mode = ConversationMode.HUMAN


async def find_conversations_awaiting_reply(
    older_than_seconds: int = 30,
    limit: int = 100,
    factory: async_sessionmaker[AsyncSession] = SessionFactory,
) -> list[tuple[uuid.UUID, uuid.UUID]]:
    """Conversaciones con mensajes sin contestar que nadie tomó (Redis caído, etc.)."""
    async with factory() as session, session.begin():
        rows = await session.execute(
            text(
                "SELECT conversation_id, tenant_id FROM conversations_awaiting_reply("
                "make_interval(secs => :secs), make_interval(secs => :max_age), :limit)"
            ),
            {
                "secs": older_than_seconds,
                "max_age": MAX_AGE.total_seconds(),
                "limit": limit,
            },
        )
        return [(row.conversation_id, row.tenant_id) for row in rows]
