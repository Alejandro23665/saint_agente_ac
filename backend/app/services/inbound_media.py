"""Procesamiento durable de adjuntos, con una concesión acotada por intento."""

import asyncio
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.session import SessionFactory, tenant_session
from app.integrations.evolution import EvolutionClient
from app.integrations.inbound_media import MediaAnalysis, MediaError, OpenRouterMedia, download_meta
from app.models import ChannelInstance, Conversation, LLMRun, Message, Tenant
from app.models.enums import Channel, ContentType, LLMRunStatus, TranscriptionStatus
from app.services import conversation_signals, files, media_formats, subscription, usage

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 3
ATTEMPT_TIMEOUT = 75
LEASE = timedelta(seconds=120)
RETENTION = timedelta(days=7)
MAX_ATTACHMENT_AGE = timedelta(hours=1)
MAX_MANUAL_RETRIES = 3
REPLY_WAIT_SECONDS = 5
BUSY = (TranscriptionStatus.PENDING, TranscriptionStatus.PROCESSING)


@dataclass(frozen=True)
class MediaJob:
    conversation_id: uuid.UUID
    contact_id: uuid.UUID
    received_at: datetime
    attempt: int
    content_type: ContentType
    external_id: str | None
    meta_url: str | None
    instance_name: str | None
    filename: str | None
    declared_bytes: int | None
    mime: str
    channel: Channel
    expired: bool
    ai_allowed: bool
    stored_data: bytes | None
    stored_mime: str | None
    transcript: str | None


@dataclass
class MediaResult:
    transcript: str | None = None
    audio: bytes | None = None
    audio_mime: str | None = None
    image: bytes | None = None
    image_mime: str | None = None
    analysis: MediaAnalysis | None = None
    model: str | None = None
    latency: int | None = None
    error: str | None = None
    retry: bool = False


async def _claim(
    message_id: uuid.UUID, tenant_id: uuid.UUID, factory: async_sessionmaker[AsyncSession]
) -> MediaJob | None:
    async with tenant_session(tenant_id, factory=factory) as session:
        message = await session.scalar(
            select(Message).where(Message.id == message_id).with_for_update(skip_locked=True)
        )
        now = datetime.now(UTC)
        if (
            message is None or message.media_event_id is None
            or message.transcription_status not in BUSY
            or message.media_due_at is None or message.media_due_at > now
        ):
            return None
        instance = await session.get(ChannelInstance, message.channel_instance_id)
        tenant = await session.get(Tenant, tenant_id)
        conversation = await session.get(Conversation, message.conversation_id)
        media = message.media or {}
        stored_data = stored_mime = None
        if message.content_type == ContentType.AUDIO and (
            message.audio_expires_at and message.audio_expires_at > now
        ):
            stored_data = await session.scalar(select(Message.audio_data).where(
                Message.id == message_id
            ))
            stored_mime = message.audio_mime
        if message.content_type == ContentType.IMAGE and (
            message.image_expires_at and message.image_expires_at > now
        ):
            stored_data = await session.scalar(select(Message.image_data).where(
                Message.id == message_id
            ))
            stored_mime = message.image_mime
        max_age = RETENTION if message.media_retries else MAX_ATTACHMENT_AGE
        expired = (
            message.created_at < now - max_age or instance.deleted_at is not None
            or not tenant.is_active or tenant.deleted_at is not None
        )
        message.transcription_status = TranscriptionStatus.PROCESSING
        message.media_due_at = now + LEASE
        message.media_attempts += 1
        mime = media.get("mime_type")
        return MediaJob(
            conversation_id=message.conversation_id,
            contact_id=conversation.contact_id,
            received_at=min(message.external_timestamp or message.created_at, message.created_at),
            attempt=message.media_attempts,
            content_type=message.content_type,
            external_id=message.external_id,
            meta_url=media.get("url"),
            instance_name=instance.evolution_instance_name,
            filename=media.get("file_name"),
            declared_bytes=media.get("file_length"),
            mime=mime if isinstance(mime, str) else "",
            channel=instance.channel,
            expired=expired,
            ai_allowed=not expired and await subscription.can_bot_answer(session, tenant),
            stored_data=stored_data,
            stored_mime=stored_mime,
            transcript=message.transcript,
        )


async def _process(
    job: MediaJob, result: MediaResult, evolution: EvolutionClient, ai: OpenRouterMedia | None
) -> None:
    if job.expired or job.attempt > MAX_ATTEMPTS:
        raise MediaError("attachment_expired")
    max_bytes = files.MAX_IMAGE_BYTES if job.content_type == ContentType.IMAGE else (
        files.MAX_FILE_BYTES
    )
    if isinstance(job.declared_bytes, int) and job.declared_bytes > max_bytes:
        raise MediaError("download_limits")
    if job.stored_data is not None:
        data, mime, filename = job.stored_data, job.stored_mime or "", None
    elif job.channel == Channel.WHATSAPP and job.instance_name and job.external_id:
        data, mime, filename = await evolution.download_media(
            job.instance_name, job.external_id, max_bytes
        )
    elif job.channel == Channel.INSTAGRAM and isinstance(job.meta_url, str):
        data, mime, filename = await download_meta(job.meta_url, max_bytes)
    else:
        raise MediaError("attachment_source")
    if not data:
        raise MediaError("attachment_empty")
    mime = (mime or job.mime).split(";", 1)[0].strip().lower()
    filename = job.filename if isinstance(job.filename, str) and job.filename else filename
    if job.content_type == ContentType.DOCUMENT:
        result.transcript = await asyncio.wait_for(
            asyncio.to_thread(media_formats.document_text, data, filename, mime), timeout=12
        )
        return
    if job.content_type == ContentType.AUDIO:
        fmt = media_formats.audio_format(data, filename, mime)
        result.audio, result.audio_mime = data, media_formats.AUDIO_MIMES[fmt]
    else:
        mime = media_formats.image_format(data, filename, mime)
        result.image, result.image_mime = data, mime
    if job.transcript:
        result.transcript = job.transcript
        return
    if ai is None or not job.ai_allowed:
        raise MediaError("media_ai_unavailable")

    started = time.monotonic()
    try:
        if job.content_type == ContentType.AUDIO:
            result.model = ai.audio_model
            result.analysis = await ai.transcribe(data, fmt)
        else:
            result.model = ai.vision_model
            result.analysis = await ai.describe(data, mime)
    finally:
        result.latency = int((time.monotonic() - started) * 1000)
    result.transcript = result.analysis.text


async def process_media(
    message_id: uuid.UUID, tenant_id: uuid.UUID, evolution: EvolutionClient,
    ai: OpenRouterMedia | None, notify: Callable[[uuid.UUID], Awaitable[None]],
    *, factory: async_sessionmaker[AsyncSession] = SessionFactory,
) -> float | None:
    job = await _claim(message_id, tenant_id, factory)
    if job is None:
        return
    await notify(job.conversation_id)
    result = MediaResult()
    try:
        async with asyncio.timeout(ATTEMPT_TIMEOUT):
            await _process(job, result, evolution, ai)
            result.transcript = (result.transcript or "").replace("\x00", "").strip()[
                :media_formats.MAX_TEXT
            ]
            if not result.transcript:
                raise MediaError("attachment_no_content")
    except MediaError as exc:
        result.error, result.retry = str(exc), exc.retryable
    except files.FileError:
        result.error = "attachment_format"
    except (httpx.HTTPError, TimeoutError):
        result.error, result.retry = "attachment_connection", True
    except Exception as exc:
        result.error = "attachment_processing"
        logger.warning("Adjunto %s: %s", message_id, type(exc).__name__)

    retry_in = 10 * job.attempt if result.retry and job.attempt < MAX_ATTEMPTS else None
    now = datetime.now(UTC)
    async with tenant_session(tenant_id, factory=factory) as session:
        if not result.error and result.transcript and job.content_type == ContentType.AUDIO:
            await conversation_signals.record_preference(
                session, tenant_id, job.contact_id, message_id, result.transcript, job.received_at
            )
        message = await session.scalar(
            select(Message).where(Message.id == message_id).with_for_update()
        )
        if message is None or message.media_attempts != job.attempt:
            await session.rollback()
            return
        if result.model:
            stats = result.analysis.usage if result.analysis else {}
            input_tokens = int(stats.get("prompt_tokens", stats.get("input_tokens", 0)))
            output_tokens = int(stats.get("completion_tokens", stats.get("output_tokens", 0)))
            session.add(LLMRun(
                tenant_id=tenant_id, conversation_id=job.conversation_id, model=result.model,
                purpose=f"multimedia_{job.content_type.value}", latency_ms=result.latency,
                status=LLMRunStatus.ERROR if result.error else LLMRunStatus.OK,
                input_tokens=input_tokens, output_tokens=output_tokens,
                router_output={"message_id": str(message_id), "usage": stats},
                error=result.error,
            ))
            await usage.record(
                session, tenant_id, llm_input_tokens=input_tokens, llm_output_tokens=output_tokens
            )
        if result.audio is not None and job.stored_data is None:
            message.audio_data = result.audio
            message.audio_mime = result.audio_mime
            message.audio_expires_at = now + RETENTION
        if result.image is not None and job.stored_data is None:
            message.image_data = result.image
            message.image_mime = result.image_mime
            message.image_expires_at = now + RETENTION
        message.media_error = result.error
        if retry_in is not None:
            message.transcription_status = TranscriptionStatus.PENDING
            message.media_due_at = now + timedelta(seconds=retry_in)
        else:
            message.transcription_status = (
                TranscriptionStatus.FAILED if result.error else TranscriptionStatus.DONE
            )
            message.media_due_at = None
            message.media_event_id = None
            metadata = dict(message.media or {})
            metadata.pop("url", None)
            if result.analysis and result.analysis.language:
                metadata["language"] = result.analysis.language
            message.media = metadata or None
            if not result.error:
                message.transcript = result.transcript
        if result.error:
            logger.warning("Adjunto %s, intento %s: %s", message_id, job.attempt, result.error)
    await notify(job.conversation_id)
    return retry_in


async def find_pending_media(
    *, factory: async_sessionmaker[AsyncSession] = SessionFactory,
) -> list[tuple[uuid.UUID, uuid.UUID]]:
    async with factory() as session, session.begin():
        return [
            (row.id, row.tenant_id)
            for row in await session.execute(text("SELECT * FROM pending_message_media()"))
        ]
