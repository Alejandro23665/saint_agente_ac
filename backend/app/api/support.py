"""Rutas privadas de soporte. Todas requieren membresía vigente y RLS."""

import logging
import uuid
from collections.abc import AsyncIterator
from datetime import date
from typing import Annotated

from arq.connections import ArqRedis
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import Factory, current_member
from app.api.webhooks import get_queue
from app.core import events
from app.core.config import get_settings
from app.core.queue import enqueue_outbound
from app.core.rate_limit import enforce_rate_limit, redis_from
from app.db.session import tenant_session
from app.integrations.llm import build_llm
from app.services import members, support, support_ai

router = APIRouter(prefix="/support", tags=["soporte"])
logger = logging.getLogger(__name__)
CurrentMember = Annotated[members.Member, Depends(current_member)]
Queue = Annotated[ArqRedis, Depends(get_queue)]
ERRORS = (
    members.NotFoundError,
    members.PermissionDeniedError,
    members.ConflictError,
    members.InvalidInputError,
    IntegrityError,
)


def _error(exc: Exception) -> HTTPException:
    if isinstance(exc, members.NotFoundError):
        return HTTPException(404, "No encontramos ese caso o cliente en este negocio")
    if isinstance(exc, members.PermissionDeniedError):
        return HTTPException(403, str(exc))
    if isinstance(exc, members.InvalidInputError):
        return HTTPException(422, str(exc))
    if isinstance(exc, IntegrityError):
        return HTTPException(409, "El caso o la operación ya existe. Recarga e inténtalo de nuevo.")
    return HTTPException(409, str(exc))


async def support_session(member: CurrentMember, factory: Factory) -> AsyncIterator[AsyncSession]:
    try:
        async with tenant_session(member.tenant_id, member.user_id, factory=factory) as db:
            yield db
    except ERRORS as exc:
        raise _error(exc) from exc


Session = Annotated[AsyncSession, Depends(support_session, scope="function")]


@router.get("", response_model=support.TicketPage)
async def list_tickets(
    member: CurrentMember,
    db: Session,
    contact_id: uuid.UUID | None = None,
    conversation_id: uuid.UUID | None = None,
    status: support.Status | None = None,
    priority: support.Priority | None = None,
    category: support.Category | None = None,
    owner_user_id: uuid.UUID | None = None,
    unassigned: bool = False,
    date_from: date | None = None,
    date_to: date | None = None,
    q: Annotated[str, Query(max_length=200)] = "",
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
):
    return await support.list_tickets(
        db,
        member,
        contact_id=contact_id,
        conversation_id=conversation_id,
        status=status,
        priority=priority,
        category=category,
        owner_user_id=owner_user_id,
        unassigned=unassigned,
        date_from=date_from,
        date_to=date_to,
        q=q,
        limit=limit,
        offset=offset,
    )


@router.post("", status_code=201, response_model=support.TicketDetail)
async def create_ticket(body: support.TicketCreate, member: CurrentMember, db: Session):
    return await support.create(db, member, body)


@router.get("/{ticket_id}", response_model=support.TicketDetail)
async def ticket(
    ticket_id: uuid.UUID,
    db: Session,
    events_offset: Annotated[int, Query(ge=0, le=100000)] = 0,
):
    return await support.detail(db, ticket_id, events_offset=events_offset)


@router.patch("/{ticket_id}", response_model=support.TicketDetail)
async def patch_ticket(
    ticket_id: uuid.UUID,
    body: support.TicketPatch,
    member: CurrentMember,
    db: Session,
):
    return await support.patch(db, member, ticket_id, body)


@router.post("/{ticket_id}/notes", response_model=support.TicketDetail)
async def note(ticket_id: uuid.UUID, body: support.TextAction, member: CurrentMember, db: Session):
    return await support.note(db, member, ticket_id, body)


@router.post("/{ticket_id}/attachments", response_model=support.TicketDetail)
async def attach(
    ticket_id: uuid.UUID,
    body: support.AttachmentInput,
    member: CurrentMember,
    db: Session,
):
    return await support.attach(db, member, ticket_id, body)


@router.post("/{ticket_id}/reply", status_code=202, response_model=support.ReplyResult)
async def reply(
    ticket_id: uuid.UUID,
    body: support.TextAction,
    member: CurrentMember,
    factory: Factory,
    queue: Queue,
    request: Request,
):
    # Guardar la respuesta y el evento en una única transacción. Solo encolar después del commit.
    try:
        async with tenant_session(member.tenant_id, member.user_id, factory=factory) as db:
            result = await support.reply(db, member, ticket_id, body)
    except ERRORS as exc:
        raise _error(exc) from exc
    if result.queued_now:
        try:
            await enqueue_outbound(queue, result.message_id, member.tenant_id)
        except Exception:
            logger.warning("El barrido de salida encolará el mensaje %s", result.message_id)
        if redis := redis_from(request):
            await events.publish(
                redis,
                member.tenant_id,
                events.CONVERSATION_CHANGED,
                conversation_id=result.conversation_id,
            )
    return result


@router.post("/{ticket_id}/escalate", response_model=support.TicketDetail)
async def escalate(
    ticket_id: uuid.UUID,
    body: support.EscalateInput,
    member: CurrentMember,
    factory: Factory,
    request: Request,
):
    try:
        async with tenant_session(member.tenant_id, member.user_id, factory=factory) as db:
            ticket = await support.ticket_for(db, ticket_id, lock=True)
            await support.escalate(db, member, ticket, body.reason)
            await db.flush()
            result = await support.detail(db, ticket_id)
    except ERRORS as exc:
        raise _error(exc) from exc
    if result.conversation_id and (redis := redis_from(request)):
        await events.publish(
            redis,
            member.tenant_id,
            events.CONVERSATION_CHANGED,
            conversation_id=result.conversation_id,
        )
    return result


@router.post("/{ticket_id}/suggest", response_model=support_ai.Suggestion)
async def suggest(ticket_id: uuid.UUID, member: CurrentMember, factory: Factory, request: Request):
    await enforce_rate_limit(
        redis_from(request),
        scope="support_ai",
        key=f"{member.tenant_id}:{member.user_id}",
        limit=5,
    )
    settings = get_settings()
    llm = build_llm(settings)
    try:
        result = await support_ai.suggest(
            member,
            ticket_id,
            llm,
            model=settings.llm_model,
            factory=factory,
        )
        if result.requires_human and (redis := redis_from(request)):
            await events.publish(redis, member.tenant_id, events.INBOX_CHANGED)
        return result
    except ERRORS as exc:
        raise _error(exc) from exc
    finally:
        if llm is not None:
            await llm.aclose()
