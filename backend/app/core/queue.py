"""Colas de trabajo (ARQ sobre Redis): nombres y cómo encolar."""

import uuid

from arq.connections import ArqRedis, RedisSettings
from redis.asyncio import ConnectionPool

from app.core.config import get_settings

# Cola rápida (webhooks + envíos salientes) y cola pesada de IA (respuestas + embeddings).
INGEST_QUEUE = "saint:ingest"
AI_QUEUE = "saint:ai"
PROCESS_WEBHOOK_EVENT = "process_webhook_event"
SEND_OUTBOUND_MESSAGE = "send_outbound_message"
REPLY_TO_CONVERSATION = "reply_to_conversation"
EMBED_KNOWLEDGE_SOURCE = "embed_knowledge_source"
PROCESS_MESSAGE_MEDIA = "process_message_media"


def _ai_queue_name(pool: ArqRedis) -> str:
    """Usa `saint:ai` cuando split_worker_queues=True; respeta colas aisladas de pruebas."""
    if get_settings().split_worker_queues and pool.default_queue_name == INGEST_QUEUE:
        return AI_QUEUE
    return pool.default_queue_name


def redis_settings(url: str) -> RedisSettings:
    return RedisSettings.from_dsn(url)


def create_queue_pool(url: str, queue_name: str = INGEST_QUEUE) -> ArqRedis:
    """Conexión para encolar. No se conecta hasta el primer uso: si Redis está caído
    al arrancar, la API arranca igual (y /health lo avisa)."""
    pool = ConnectionPool.from_url(url, socket_connect_timeout=2, socket_timeout=2)
    return ArqRedis(connection_pool=pool, default_queue_name=queue_name)


def webhook_job_id(event_id: uuid.UUID) -> str:
    # Mismo id de trabajo para el mismo aviso: ARQ no lo encola dos veces si ya está
    # en la cola (por ejemplo, si el barrido lo vuelve a encontrar).
    return f"webhook-event:{event_id}"


async def enqueue_webhook_event(pool: ArqRedis, event_id: uuid.UUID, tenant_id: uuid.UUID) -> bool:
    """Encola el aviso. Devuelve False si ya estaba en la cola."""
    job = await pool.enqueue_job(
        PROCESS_WEBHOOK_EVENT,
        str(event_id),
        str(tenant_id),
        _job_id=webhook_job_id(event_id),
        # La cola de la conexión: saint:ingest (las pruebas usan otra para no mezclarse).
        _queue_name=pool.default_queue_name,
    )
    return job is not None


def outbound_job_id(message_id: uuid.UUID) -> str:
    return f"outbound-message:{message_id}"


async def enqueue_outbound(pool: ArqRedis, message_id: uuid.UUID, tenant_id: uuid.UUID) -> bool:
    """Encola el envío de un mensaje saliente. Devuelve False si ya estaba en la cola."""
    job = await pool.enqueue_job(
        SEND_OUTBOUND_MESSAGE,
        str(message_id),
        str(tenant_id),
        _job_id=outbound_job_id(message_id),
        _queue_name=pool.default_queue_name,
    )
    return job is not None


def reply_job_id(conversation_id: uuid.UUID) -> str:
    # Un solo trabajo de respuesta por conversación: si el cliente manda 3 mensajes
    # seguidos, el 2.º y el 3.º no crean trabajos nuevos (el que hay ya los verá).
    return f"reply:{conversation_id}"


async def enqueue_reply(
    pool: ArqRedis, conversation_id: uuid.UUID, tenant_id: uuid.UUID, delay_seconds: float
) -> bool:
    """Programa la respuesta del bot para dentro de delay_seconds (la espera de 15 s)."""
    job = await pool.enqueue_job(
        REPLY_TO_CONVERSATION,
        str(conversation_id),
        str(tenant_id),
        _job_id=reply_job_id(conversation_id),
        _defer_by=delay_seconds,
        _queue_name=_ai_queue_name(pool),
    )
    return job is not None


async def enqueue_knowledge(pool: ArqRedis, source_id: uuid.UUID, tenant_id: uuid.UUID) -> None:
    """Encola el cálculo de embeddings de un documento del conocimiento (bloque 5.7).

    Sin id de trabajo fijo: un reintento debe poder encolarse aunque ARQ aún recuerde el
    trabajo anterior. Si por error corren dos a la vez, el segundo ve el documento ya
    listo y no hace nada."""
    await pool.enqueue_job(
        EMBED_KNOWLEDGE_SOURCE,
        str(source_id),
        str(tenant_id),
        _queue_name=_ai_queue_name(pool),
    )


async def enqueue_message_media(
    pool: ArqRedis, message_id: uuid.UUID, tenant_id: uuid.UUID
) -> bool:
    job = await pool.enqueue_job(
        PROCESS_MESSAGE_MEDIA, str(message_id), str(tenant_id),
        _job_id=f"message-media:{message_id}", _queue_name=_ai_queue_name(pool),
    )
    return job is not None
