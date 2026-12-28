"""Rutas de la bandeja del panel: /conversations/...

- GET  /conversations                       la bandeja (filtros y páginas)
- GET  /conversations/counts                los contadores de Inicio (todas las abiertas)
- GET  /conversations/{id}                  una conversación
- GET  /conversations/{id}/messages         sus mensajes (páginas hacia atrás)
- POST /conversations/{id}/messages         contestar como persona
- POST /conversations/{id}/take             tomarla (el bot deja de contestar)
- POST /conversations/{id}/release          devolverla al bot
- POST /conversations/{id}/assign           asignarla a alguien (dueño y administrador)
- POST /conversations/{id}/close            cerrarla

Qué puede hacer cada rol: ver services/inbox.py.
"""

import logging
import uuid
from datetime import date, datetime
from typing import Annotated

from arq.connections import ArqRedis
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from redis.asyncio import Redis

from app.api.auth import Factory, client_ip, current_member, get_redis
from app.api.webhooks import get_queue
from app.core import events
from app.core.queue import enqueue_message_media, enqueue_outbound
from app.models.enums import (
    Channel,
    ContentType,
    ConversationMode,
    ConversationStatus,
    TranscriptionStatus,
)
from app.services import inbox, members
from app.services.conversation_intelligence import Insight
from app.services.members import Member

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/conversations", tags=["bandeja de conversaciones"])

CurrentMember = Annotated[Member, Depends(current_member)]
RedisDep = Annotated[Redis, Depends(get_redis)]


# --- Lo que recibe y devuelve la API ---


class ContactOut(BaseModel):
    id: uuid.UUID
    name: str | None
    phone: str | None
    is_group: bool = False


class AssignedOut(BaseModel):
    user_id: uuid.UUID
    name: str | None


class LastMessageOut(BaseModel):
    text: str | None
    direction: str


class ConversationOut(BaseModel):
    id: uuid.UUID
    status: str  # open | closed
    mode: str  # bot | human | paused
    contact: ContactOut
    number_id: uuid.UUID
    number_phone: str | None
    assigned: AssignedOut | None
    last_message: LastMessageOut | None
    last_message_at: datetime | None
    waiting_reply: bool
    needs_followup: bool = False
    handoff_note: str | None = None
    created_at: datetime
    channel: str = "whatsapp"  # whatsapp | instagram


class MessageOut(BaseModel):
    id: uuid.UUID
    direction: str  # inbound | outbound
    # contact | bot | human_panel | human_phone | system
    sender_type: str
    sender_name: str | None  # quién contestó desde el panel
    content_type: str
    text: str | None
    transcript: str | None
    transcription_status: TranscriptionStatus
    audio_available: bool
    image_available: bool
    media_error: str | None
    media_retry_available: bool
    status: str
    error: str | None
    created_at: datetime


class InsightOut(Insight):
    intent_label: str
    source: str
    updated_at: datetime
    automated_detected: bool = False


class ConversationDetailOut(ConversationOut):
    intelligence: InsightOut | None = None
    analysis_pending: bool = False
    opted_out_at: datetime | None = None


class ReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=inbox.MAX_TEXT)


class ReplyOut(BaseModel):
    message_id: uuid.UUID


class AssignIn(BaseModel):
    user_id: uuid.UUID | None


# --- Ayudantes ---


def _out(row: inbox.ConversationRow) -> ConversationOut:
    return ConversationOut(
        id=row.id,
        status=row.status.value,
        mode=row.mode.value,
        contact=ContactOut(
            id=row.contact_id, name=row.contact_name, phone=row.contact_phone,
            is_group=row.contact_is_group,
        ),
        number_id=row.number_id,
        number_phone=row.number_phone,
        assigned=(
            AssignedOut(user_id=row.assigned_user_id, name=row.assigned_user_name)
            if row.assigned_user_id
            else None
        ),
        last_message=(
            LastMessageOut(text=row.last_message_text, direction=row.last_message_direction.value)
            if row.last_message_direction
            else None
        ),
        last_message_at=row.last_message_at,
        waiting_reply=bool(row.waiting_reply),
        needs_followup=bool(row.needs_followup),
        handoff_note=row.handoff_note if row.needs_followup else None,
        created_at=row.created_at,
        channel=row.channel.value,
    )


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, members.PermissionDeniedError):
        return HTTPException(status.HTTP_403_FORBIDDEN, str(exc))
    if isinstance(exc, members.ConflictError):
        return HTTPException(status.HTTP_409_CONFLICT, str(exc))
    if isinstance(exc, members.InvalidInputError):
        return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc))
    return HTTPException(status.HTTP_404_NOT_FOUND, "Esa conversación no existe en este negocio")


ERRORS = (
    members.PermissionDeniedError,
    members.ConflictError,
    members.InvalidInputError,
    members.NotFoundError,
)


async def _changed(redis: Redis, member: Member, conversation_id: uuid.UUID) -> None:
    """Avisa a los paneles abiertos del negocio que esta conversación cambió."""
    await events.publish(
        redis, member.tenant_id, events.CONVERSATION_CHANGED, conversation_id=conversation_id
    )


def _done() -> Response:
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Rutas ---


@router.get("", response_model=list[ConversationOut])
async def list_conversations(
    member: CurrentMember,
    factory: Factory,
    status_: Annotated[str, Query(alias="status", pattern="^(open|closed|all)$")] = "open",
    mode: ConversationMode | None = None,
    mine: bool = False,
    waiting: bool = False,
    number_id: uuid.UUID | None = None,
    channel: Channel | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    in_messages: bool = False,
    date_from: date | None = None,
    date_to: date | None = None,
    before: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = inbox.PAGE_SIZE,
) -> list[ConversationOut]:
    """Filtros: status (open/closed/all), mode (bot/human), mine (asignadas a mí), number_id,
    channel (whatsapp/instagram), q (nombre o teléfono; con in_messages también el texto de los
    mensajes), date_from/date_to (días del negocio, incluidos). Página siguiente: before =
    last_message_at de la última fila."""
    rows = await inbox.list_conversations(
        member,
        status=None if status_ == "all" else ConversationStatus(status_),
        mode=mode,
        mine=mine,
        waiting=waiting,
        number_id=number_id,
        channel=channel,
        search=q,
        search_messages=in_messages,
        date_from=date_from,
        date_to=date_to,
        before=before,
        limit=limit,
        factory=factory,
    )
    return [_out(r) for r in rows]


class CountsOut(BaseModel):
    open: int
    waiting: int
    human: int
    mine: int


# Va antes de /{conversation_id}: si no, "counts" se leería como un id.
@router.get("/counts", response_model=CountsOut)
async def count_conversations(member: CurrentMember, factory: Factory) -> CountsOut:
    """Abiertas, esperando respuesta, atendidas por una persona y asignadas a mí."""
    counts = await inbox.count_conversations(member, factory=factory)
    return CountsOut(open=counts.open, waiting=counts.waiting, human=counts.human, mine=counts.mine)


@router.get("/{conversation_id}", response_model=ConversationDetailOut)
async def get_conversation(
    conversation_id: uuid.UUID, member: CurrentMember, factory: Factory
) -> ConversationDetailOut:
    try:
        row = await inbox.get_conversation(member, conversation_id, factory=factory)
    except ERRORS as exc:
        raise _http_error(exc) from exc
    return ConversationDetailOut(
        **_out(row).model_dump(),
        intelligence=InsightOut(**row.intelligence, summary=row.summary or "")
        if row.intelligence else None,
        analysis_pending=row.analysis_due_at is not None,
        opted_out_at=row.opted_out_at,
    )


@router.get("/{conversation_id}/messages", response_model=list[MessageOut])
async def list_messages(
    conversation_id: uuid.UUID,
    member: CurrentMember,
    factory: Factory,
    before: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = inbox.MESSAGES_PAGE_SIZE,
) -> list[MessageOut]:
    try:
        rows = await inbox.list_messages(
            member, conversation_id, before=before, limit=limit, factory=factory
        )
    except ERRORS as exc:
        raise _http_error(exc) from exc
    return [
        MessageOut(
            id=m.id,
            direction=m.direction.value,
            sender_type=m.sender_type.value,
            sender_name=m.sender_name,
            content_type=str(m.content_type),
            text=m.text,
            transcript=m.transcript,
            transcription_status=m.transcription_status,
            audio_available=m.audio_available,
            image_available=m.image_available,
            media_error=m.media_error,
            media_retry_available=m.media_retry_available,
            status=m.status.value,
            error=m.error,
            created_at=m.created_at,
        )
        for m in rows
    ]


async def _attachment(
    conversation_id: uuid.UUID, message_id: uuid.UUID, kind: ContentType,
    member: Member, factory: Factory,
) -> Response:
    try:
        data, mime = await inbox.get_media(
            member, conversation_id, message_id, kind, factory=factory,
        )
    except members.NotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "El adjunto no está disponible") from exc
    return Response(
        data, media_type=mime,
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/{conversation_id}/messages/{message_id}/audio", response_class=Response)
async def get_message_audio(
    conversation_id: uuid.UUID, message_id: uuid.UUID, member: CurrentMember, factory: Factory,
) -> Response:
    return await _attachment(conversation_id, message_id, ContentType.AUDIO, member, factory)


@router.get("/{conversation_id}/messages/{message_id}/image", response_class=Response)
async def get_message_image(
    conversation_id: uuid.UUID, message_id: uuid.UUID, member: CurrentMember, factory: Factory,
) -> Response:
    return await _attachment(conversation_id, message_id, ContentType.IMAGE, member, factory)


@router.post("/{conversation_id}/messages/{message_id}/retry-media", status_code=202)
async def retry_message_media(
    conversation_id: uuid.UUID, message_id: uuid.UUID, member: CurrentMember, factory: Factory,
    queue: Annotated[ArqRedis, Depends(get_queue)], redis: RedisDep,
) -> ReplyOut:
    try:
        await inbox.retry_media(member, conversation_id, message_id, factory=factory)
    except ERRORS as exc:
        raise _http_error(exc) from exc
    try:
        await enqueue_message_media(queue, message_id, member.tenant_id)
    except Exception:
        logger.warning("El barrido volverá a encolar el adjunto %s", message_id)
    await _changed(redis, member, conversation_id)
    return ReplyOut(message_id=message_id)


@router.post(
    "/{conversation_id}/messages", response_model=ReplyOut, status_code=status.HTTP_202_ACCEPTED
)
async def reply(
    conversation_id: uuid.UUID,
    body: ReplyIn,
    member: CurrentMember,
    factory: Factory,
    queue: Annotated[ArqRedis, Depends(get_queue)],
    redis: RedisDep,
) -> ReplyOut:
    """202: el mensaje quedó en la cola de salida; el estado (sent, delivered...) se ve
    después en los mensajes de la conversación."""
    try:
        message_id = await inbox.send_reply(member, conversation_id, body.text, factory=factory)
    except ERRORS as exc:
        raise _http_error(exc) from exc
    # Si Redis fallara aquí, el barrido del worker encuentra el mensaje en cola y lo envía.
    try:
        await enqueue_outbound(queue, message_id, member.tenant_id)
    except Exception:
        logger.exception("No se pudo encolar %s; lo enviará el barrido del worker", message_id)
    await _changed(redis, member, conversation_id)
    return ReplyOut(message_id=message_id)


@router.post("/{conversation_id}/take", status_code=status.HTTP_204_NO_CONTENT)
async def take(
    conversation_id: uuid.UUID, member: CurrentMember, factory: Factory, redis: RedisDep
) -> Response:
    try:
        await inbox.take(member, conversation_id, factory=factory)
    except ERRORS as exc:
        raise _http_error(exc) from exc
    await _changed(redis, member, conversation_id)
    return _done()


@router.post("/{conversation_id}/release", status_code=status.HTTP_204_NO_CONTENT)
async def release(
    conversation_id: uuid.UUID, member: CurrentMember, factory: Factory, redis: RedisDep
) -> Response:
    try:
        await inbox.release(member, conversation_id, factory=factory)
    except ERRORS as exc:
        raise _http_error(exc) from exc
    await _changed(redis, member, conversation_id)
    return _done()


@router.post("/{conversation_id}/assign", status_code=status.HTTP_204_NO_CONTENT)
async def assign(
    conversation_id: uuid.UUID,
    body: AssignIn,
    member: CurrentMember,
    factory: Factory,
    request: Request,
    redis: RedisDep,
) -> Response:
    try:
        await inbox.assign(
            member, conversation_id, body.user_id, ip=client_ip(request), factory=factory
        )
    except ERRORS as exc:
        raise _http_error(exc) from exc
    await _changed(redis, member, conversation_id)
    return _done()


@router.post("/{conversation_id}/close", status_code=status.HTTP_204_NO_CONTENT)
async def close(
    conversation_id: uuid.UUID,
    member: CurrentMember,
    factory: Factory,
    request: Request,
    redis: RedisDep,
) -> Response:
    try:
        await inbox.close(member, conversation_id, ip=client_ip(request), factory=factory)
    except ERRORS as exc:
        raise _http_error(exc) from exc
    await _changed(redis, member, conversation_id)
    return _done()
