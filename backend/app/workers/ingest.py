"""Worker de Saint: procesa los avisos de Evolution, contesta y envía los mensajes.

Para arrancarlo (en otra terminal, junto a la API):
    uv run arq app.workers.ingest.WorkerSettings
"""

import logging
import uuid
from typing import Any

from arq import Retry, cron
from arq.worker import func
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core import events
from app.core.config import get_settings
from app.core.queue import (
    AI_QUEUE,
    EMBED_KNOWLEDGE_SOURCE,
    INGEST_QUEUE,
    PROCESS_MESSAGE_MEDIA,
    PROCESS_WEBHOOK_EVENT,
    REPLY_TO_CONVERSATION,
    SEND_OUTBOUND_MESSAGE,
    enqueue_message_media,
    enqueue_outbound,
    enqueue_reply,
    enqueue_webhook_event,
    redis_settings,
)
from app.db.session import build_engine
from app.integrations.embeddings import OpenRouterEmbedder
from app.integrations.evolution import EvolutionClient
from app.integrations.facebook import FacebookClient
from app.integrations.inbound_media import OpenRouterMedia
from app.integrations.instagram import InstagramClient
from app.integrations.llm import build_llm
from app.services import (
    agents,
    campaigns,
    conversation_intelligence,
    followups,
    inbound_media,
    rules,
)
from app.services.bot_reply import (
    DEBOUNCE_SECONDS,
    ReplyOutcome,
    answer_conversation,
    find_conversations_awaiting_reply,
)
from app.services.instagram import refresh_due_tokens
from app.services.knowledge import embed_source
from app.services.outbound import (
    Senders,
    SendOutcome,
    fail_stuck_sending,
    find_queued_messages,
    send_queued_message,
)
from app.services.webhook_processing import (
    MAX_ATTEMPTS,
    Outcome,
    Result,
    find_stuck_events,
    process_event,
)

logger = logging.getLogger(__name__)

# Espera antes de reintentar: 10 s, 20 s, 40 s, 80 s...
RETRY_BASE_SECONDS = 10
# Intentos de envío de un mensaje antes de marcarlo como 'failed'.
MAX_SEND_TRIES = 5
# Cada vez que el cliente sigue escribiendo, el trabajo de respuesta se aplaza (Retry).
# Con la espera máxima de 2 min nunca llega a tantos; es solo un tope de seguridad.
MAX_REPLY_TRIES = 200


async def startup(ctx: dict[str, Any]) -> None:
    settings = get_settings()
    # Igual que la API: sin claves o con configuración insegura, el worker no arranca.
    settings.check_startup()
    # Las URLs de adjuntos de Meta contienen firmas privadas.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("pypdf").setLevel(logging.CRITICAL)
    ctx["engine"] = build_engine(settings.database_url)
    ctx["factory"] = async_sessionmaker(ctx["engine"], expire_on_commit=False)
    ctx["evolution"] = EvolutionClient.from_settings(settings)
    # Instagram (Meta): cada método solo si está configurado. Instagram Login usa
    # INSTAGRAM_APP_ID/SECRET; Facebook Login, META_APP_ID/SECRET. Si falta, queda None y
    # las cuentas de ese método no se pueden enviar ni renovar.
    ctx["instagram"] = (
        InstagramClient.from_settings(settings) if settings.instagram_configured else None
    )
    ctx["facebook"] = (
        FacebookClient.from_settings(settings) if settings.facebook_configured else None
    )
    # Sin ANTHROPIC_API_KEY queda en None y el bot contesta con un eco.
    ctx["llm"] = build_llm(settings)
    if ctx["llm"] is None:
        logger.warning(
            "Sin clave del modelo de IA (%s): el bot contestará con un eco", settings.llm_provider
        )
    # Sin OPENROUTER_API_KEY queda en None: el conocimiento subido queda 'failed' con el
    # aviso, y se reintenta desde el panel cuando la clave esté.
    ctx["embedder"] = OpenRouterEmbedder.from_settings(settings)
    key = settings.openrouter_api_key.get_secret_value()
    ctx["media_ai"] = (
        OpenRouterMedia(key, settings.transcription_model, settings.vision_model) if key else None
    )


async def shutdown(ctx: dict[str, Any]) -> None:
    await ctx["evolution"].aclose()
    for name in ("instagram", "facebook", "media_ai"):
        if ctx.get(name) is not None:
            await ctx[name].aclose()
    if ctx.get("llm") is not None:
        await ctx["llm"].aclose()
    if ctx.get("embedder") is not None:
        await ctx["embedder"].aclose()
    await ctx["engine"].dispose()


async def process_webhook_event(ctx: dict[str, Any], event_id: str, tenant_id: str) -> str:
    result = await process_event(uuid.UUID(event_id), uuid.UUID(tenant_id), factory=ctx["factory"])
    if result.outcome == Outcome.RETRY:
        raise Retry(defer=RETRY_BASE_SECONDS * 2 ** (result.attempts - 1))
    if result.outcome == Outcome.PROCESSED:
        await _notify_panel(ctx, uuid.UUID(tenant_id), result)
    if result.media_message_id is not None:
        await enqueue_message_media(ctx["redis"], result.media_message_id, uuid.UUID(tenant_id))
    if result.reply_conversation_id is not None:
        # Mensaje nuevo del cliente: la respuesta sale dentro de 15 s si no escribe más.
        # Si ya había una respuesta programada para este chat, no se crea otra.
        await enqueue_reply(
            ctx["redis"], result.reply_conversation_id, uuid.UUID(tenant_id), DEBOUNCE_SECONDS
        )
    return result.outcome.value


async def process_message_media(ctx: dict[str, Any], message_id: str, tenant_id: str) -> None:
    tenant = uuid.UUID(tenant_id)

    async def notify(conversation_id: uuid.UUID) -> None:
        await events.publish(
            ctx["redis"], tenant, events.CONVERSATION_CHANGED, conversation_id=conversation_id
        )

    retry_in = await inbound_media.process_media(
        uuid.UUID(message_id), tenant, ctx["evolution"], ctx.get("media_ai"), notify,
        factory=ctx["factory"],
    )
    if retry_in is not None:
        raise Retry(defer=retry_in)


async def _notify_panel(ctx: dict[str, Any], tenant_id: uuid.UUID, result: Result) -> None:
    """Avisa al panel de lo que acaba de cambiar (ya guardado en la base de datos)."""
    if result.event_type == "connection.update":
        await events.publish(ctx["redis"], tenant_id, events.NUMBERS_CHANGED)
    elif result.reply_conversation_id is not None:
        await events.publish(
            ctx["redis"],
            tenant_id,
            events.CONVERSATION_CHANGED,
            conversation_id=result.reply_conversation_id,
        )
    else:
        # Por ejemplo, un mensaje que pasó a entregado o leído.
        await events.publish(ctx["redis"], tenant_id, events.INBOX_CHANGED)


async def send_outbound_message(ctx: dict[str, Any], message_id: str, tenant_id: str) -> str:
    result = await send_queued_message(
        uuid.UUID(message_id),
        uuid.UUID(tenant_id),
        Senders(
            evolution=ctx["evolution"],
            instagram=ctx.get("instagram"),
            facebook=ctx.get("facebook"),
        ),
        final_attempt=ctx.get("job_try", 1) >= MAX_SEND_TRIES,
        factory=ctx["factory"],
    )
    if result.outcome == SendOutcome.RETRY:
        raise Retry(defer=RETRY_BASE_SECONDS * 2 ** (ctx.get("job_try", 1) - 1))
    if result.outcome in (SendOutcome.SENT, SendOutcome.FAILED, SendOutcome.UNKNOWN):
        # El mensaje cambió de estado (enviado o fallido): el panel lo muestra.
        await events.publish(ctx["redis"], uuid.UUID(tenant_id), events.INBOX_CHANGED)
    return result.outcome.value


async def reply_to_conversation(ctx: dict[str, Any], conversation_id: str, tenant_id: str) -> str:
    conversation = uuid.UUID(conversation_id)
    tenant = uuid.UUID(tenant_id)
    settings = get_settings()
    updated = await conversation_intelligence.analyze_due(
        conversation, tenant, ctx.get("llm"),
        model=settings.llm_model if settings.llm_provider == "openrouter" else agents.DEFAULT_MODEL,
        factory=ctx["factory"],
    )
    if updated:
        await events.publish(
            ctx["redis"], tenant, events.CONVERSATION_CHANGED, conversation_id=conversation,
        )
    result = await answer_conversation(
        conversation,
        tenant,
        llm=ctx.get("llm"),
        embedder=ctx.get("embedder"),
        factory=ctx["factory"],
    )
    if result.outcome in (ReplyOutcome.WAIT, ReplyOutcome.ERROR):
        # El cliente escribió hace menos de 15 s (o la IA falló un momento): volver a
        # mirar cuando toque.
        raise Retry(defer=result.wait_seconds)
    if result.outcome in (ReplyOutcome.REPLIED, ReplyOutcome.HANDOFF, ReplyOutcome.AFTER_HOURS):
        # Se encoló un mensaje (o el bot se quedó callado fuera de horario): si hay uno,
        # se envía; y en todos los casos se avisa al panel de que la conversación cambió.
        if result.message_id is not None:
            await enqueue_outbound(ctx["redis"], result.message_id, uuid.UUID(tenant_id))
        await events.publish(
            ctx["redis"],
            uuid.UUID(tenant_id),
            events.CONVERSATION_CHANGED,
            conversation_id=conversation_id,
        )
    return result.outcome.value


async def embed_knowledge_source(ctx: dict[str, Any], source_id: str, tenant_id: str) -> str:
    """Pide los embeddings de un documento subido desde el panel (bloque 5.7)."""
    result = await embed_source(
        uuid.UUID(tenant_id),
        uuid.UUID(source_id),
        embedder=ctx.get("embedder"),
        factory=ctx["factory"],
    )
    if result is None:
        return "skipped"  # ya estaba listo o lo borraron
    await events.publish(
        ctx["redis"], uuid.UUID(tenant_id), events.KNOWLEDGE_CHANGED, source_id=source_id
    )
    return result.status.value


async def requeue_stuck_events(ctx: dict[str, Any]) -> int:
    """Cada minuto: vuelve a encolar avisos, respuestas y envíos que quedaron sin encolar."""
    queued = 0
    for message_id, tenant_id in await inbound_media.find_pending_media(factory=ctx["factory"]):
        queued += await enqueue_message_media(ctx["redis"], message_id, tenant_id)
    for event_id, tenant_id in await find_stuck_events(factory=ctx["factory"]):
        queued += await enqueue_webhook_event(ctx["redis"], event_id, tenant_id)
    for message_id, tenant_id in await find_queued_messages(factory=ctx["factory"]):
        queued += await enqueue_outbound(ctx["redis"], message_id, tenant_id)
    for conversation_id, tenant_id in await conversation_intelligence.find_due_analysis(
        factory=ctx["factory"],
    ):
        queued += await enqueue_reply(ctx["redis"], conversation_id, tenant_id, 0)
    for conversation_id, tenant_id in await find_conversations_awaiting_reply(
        factory=ctx["factory"]
    ):
        queued += await enqueue_reply(ctx["redis"], conversation_id, tenant_id, 0)
    for timer_id, tenant_id in await rules.find_due_timers(factory=ctx["factory"]):
        conv_id, outbound_id = await rules.fire_due_timer(
            timer_id, tenant_id, factory=ctx["factory"]
        )
        if outbound_id is not None:
            queued += await enqueue_outbound(ctx["redis"], outbound_id, tenant_id)
        if conv_id is not None:
            await events.publish(
                ctx["redis"], tenant_id, events.CONVERSATION_CHANGED, conversation_id=conv_id
            )
    for tenant_id in await followups.find_active_tenants(factory=ctx["factory"]):
        await followups.discover_for_tenant(tenant_id, factory=ctx["factory"])
    for job_id, tenant_id in await followups.find_due_jobs(factory=ctx["factory"]):
        conv_id, outbound_id = await followups.execute_due_job(
            job_id, tenant_id, factory=ctx["factory"]
        )
        if outbound_id is not None:
            queued += await enqueue_outbound(ctx["redis"], outbound_id, tenant_id)
        if conv_id is not None:
            await events.publish(
                ctx["redis"], tenant_id, events.CONVERSATION_CHANGED, conversation_id=conv_id
            )
    for campaign_id, tenant_id in await campaigns.find_due_campaigns(factory=ctx["factory"]):
        await campaigns.process_campaign_batch(
            campaign_id,
            tenant_id,
            sender=ctx.get("whatsapp_cloud_sender"),
            factory=ctx["factory"],
        )
    if queued:
        logger.info("Barrido: %s trabajos pendientes vueltos a encolar", queued)
    # Mensajes atascados en 'sending' (sin confirmación de Evolution): quedan fallidos y
    # la bandeja se actualiza para que el negocio lo vea.
    stuck = await fail_stuck_sending(factory=ctx["factory"])
    for tenant_id in {tenant_id for _, tenant_id in stuck}:
        await events.publish(ctx["redis"], tenant_id, events.INBOX_CHANGED)
    return queued


async def refresh_instagram_tokens(ctx: dict[str, Any]) -> int:
    """Una vez al día: renueva los tokens de Instagram que están por vencer."""
    ig = ctx.get("instagram")
    if ig is None:
        return 0
    touched = await refresh_due_tokens(ig, factory=ctx["factory"])
    for tenant_id in set(touched):
        await events.publish(ctx["redis"], tenant_id, events.NUMBERS_CHANGED)
    return len(touched)


async def purge_old_records(ctx: dict[str, Any]) -> dict[str, int]:
    """Una vez al día: purga webhook_events/refresh_tokens (>30d) y llm_runs (>90d)."""
    async with ctx["factory"]() as session, session.begin():
        await session.execute(text("SELECT purge_expired_audio()"))
        await session.execute(text("SELECT purge_expired_images()"))
        row = (
            await session.execute(
                text("SELECT * FROM purge_old_operational_records(:wh, :tok, :llm)"),
                {"wh": 30, "tok": 30, "llm": 90},
            )
        ).one()
    counts = {
        "webhook_events": int(row.webhook_events_deleted),
        "refresh_tokens": int(row.refresh_tokens_deleted),
        "llm_runs": int(row.llm_runs_deleted),
    }
    if any(counts.values()):
        logger.info("Purga diaria completada: %s", counts)
    return counts


class WorkerSettings:
    functions = [
        func(process_webhook_event, name=PROCESS_WEBHOOK_EVENT),
        func(send_outbound_message, name=SEND_OUTBOUND_MESSAGE),
        # keep_result=0: al terminar se borra, y el próximo mensaje del cliente puede
        # programar otra respuesta enseguida (con el mismo id de trabajo).
        func(
            reply_to_conversation,
            name=REPLY_TO_CONVERSATION,
            max_tries=MAX_REPLY_TRIES,
            keep_result=0,
        ),
        # Un intento: OpenRouter ya se reintenta por dentro; si falla, queda 'failed' y
        # se reintenta desde el panel.
        func(embed_knowledge_source, name=EMBED_KNOWLEDGE_SOURCE, max_tries=1),
        func(process_message_media, name=PROCESS_MESSAGE_MEDIA, keep_result=0, timeout=90),
    ]
    cron_jobs = [
        cron(requeue_stuck_events, second=0, run_at_startup=True),
        # Renovación del token de Instagram: una vez al día, de madrugada.
        cron(refresh_instagram_tokens, hour=3, minute=0),
        # Purga de tablas operativas: una vez al día, a las 04:00 UTC.
        cron(purge_old_records, hour=4, minute=0),
    ]
    on_startup = startup
    on_shutdown = shutdown
    queue_name = INGEST_QUEUE
    redis_settings = redis_settings(get_settings().redis_url)
    # Un intento más que los nuestros: el último lo marca como 'failed' en la base.
    max_tries = MAX_ATTEMPTS + 1
    # El resultado se guarda poco: así el mismo aviso se puede volver a encolar pronto.
    keep_result = 60
    max_jobs = 25


class AIWorkerSettings:
    """Worker dedicado a tareas pesadas de IA (respuestas y embeddings) cuando
    SPLIT_WORKER_QUEUES=true, evitando Head-of-Line Blocking sobre webhooks y envíos."""

    functions = [
        func(
            reply_to_conversation,
            name=REPLY_TO_CONVERSATION,
            max_tries=MAX_REPLY_TRIES,
            keep_result=0,
        ),
        func(embed_knowledge_source, name=EMBED_KNOWLEDGE_SOURCE, max_tries=1),
        func(process_message_media, name=PROCESS_MESSAGE_MEDIA, keep_result=0, timeout=90),
    ]
    on_startup = startup
    on_shutdown = shutdown
    queue_name = AI_QUEUE
    redis_settings = redis_settings(get_settings().redis_url)
    max_tries = MAX_ATTEMPTS + 1
    keep_result = 60
    max_jobs = 15
