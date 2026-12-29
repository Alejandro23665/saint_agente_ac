"""Operaciones de soporte. Todas se ejecutan dentro de tenant_session."""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, StringConstraints, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Contact,
    Conversation,
    Message,
    SalesOpportunity,
    SupportEvent,
    SupportTicket,
    Tenant,
    TenantMembership,
    User,
)
from app.models.enums import ContentType, ConversationMode, ConversationStatus, HandoffReason
from app.services import audit, inbox
from app.services.members import (
    ConflictError,
    InvalidInputError,
    Member,
    NotFoundError,
    PermissionDeniedError,
    can_edit_tenant,
)

Status = Literal["new", "in_progress", "waiting_customer", "waiting_team", "resolved", "closed"]
Priority = Literal["low", "normal", "high", "urgent"]
Category = Literal["general", "technical", "billing", "complaint", "account", "other"]
ACTIVE = ("new", "in_progress", "waiting_customer", "waiting_team")
TRANSITIONS = {
    **{state: set(ACTIVE) | {"resolved"} for state in ACTIVE},
    "resolved": {"closed", "in_progress"},
    "closed": {"in_progress"},
}
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
BodyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4096)]


class CleanInput(BaseModel):
    @field_validator("*", mode="after")
    @classmethod
    def no_null_bytes(cls, value):
        if isinstance(value, str) and "\x00" in value:
            raise ValueError("El texto contiene caracteres no válidos")
        return value


class TicketCreate(CleanInput):
    contact_id: uuid.UUID
    conversation_id: uuid.UUID | None = None
    opportunity_id: uuid.UUID | None = None
    owner_user_id: uuid.UUID | None = None
    subject: ShortText
    description: BodyText
    category: Category = "general"
    priority: Priority = "normal"
    request_id: uuid.UUID


class TicketPatch(CleanInput):
    subject: ShortText | None = None
    description: BodyText | None = None
    category: Category | None = None
    priority: Priority | None = None
    status: Status | None = None
    owner_user_id: uuid.UUID | None = None
    conversation_id: uuid.UUID | None = None
    opportunity_id: uuid.UUID | None = None
    expected_updated_at: datetime


class TextAction(CleanInput):
    text: BodyText
    request_id: uuid.UUID


class AttachmentInput(BaseModel):
    message_id: uuid.UUID
    request_id: uuid.UUID


class EscalateInput(CleanInput):
    reason: ShortText


class TicketView(BaseModel):
    id: uuid.UUID
    contact_id: uuid.UUID
    contact_name: str | None
    conversation_id: uuid.UUID | None
    opportunity_id: uuid.UUID | None
    owner_user_id: uuid.UUID | None
    owner_name: str | None
    subject: str
    description: str
    category: Category
    priority: Priority
    status: Status
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None
    closed_at: datetime | None


class EventView(BaseModel):
    id: uuid.UUID
    kind: str
    actor_user_id: uuid.UUID | None
    actor_name: str | None
    body: str | None
    details: dict
    message_id: uuid.UUID | None
    conversation_id: uuid.UUID | None
    message_status: str | None
    content_type: str | None
    media_available: bool = False
    created_at: datetime


class TicketDetail(TicketView):
    events: list[EventView]
    events_next_offset: int | None = None


class TicketPage(BaseModel):
    items: list[TicketView]
    next_offset: int | None = None


def validate_transition(previous: str, requested: str) -> None:
    if requested != previous and requested not in TRANSITIONS[previous]:
        raise ConflictError("Resuelve el ticket antes de cerrarlo o reábrelo para continuar.")


def _ticket_view(ticket: SupportTicket, contact: Contact, owner: str | None) -> TicketView:
    return TicketView(
        **{
            key: getattr(ticket, key)
            for key in TicketView.model_fields
            if key not in {"contact_name", "owner_name"}
        },
        contact_name=contact.crm_name
        or contact.display_name
        or contact.crm_phone
        or contact.phone_e164,
        owner_name=owner,
    )


def _query():
    return (
        select(SupportTicket, Contact, User.full_name)
        .join(Contact, Contact.id == SupportTicket.contact_id)
        .outerjoin(User, User.id == SupportTicket.owner_user_id)
    )


async def ticket_for(session: AsyncSession, ticket_id: uuid.UUID, *, lock=False) -> SupportTicket:
    query = select(SupportTicket).where(SupportTicket.id == ticket_id)
    ticket = await session.scalar(query.with_for_update() if lock else query)
    if ticket is None:
        raise NotFoundError
    return ticket


async def _contact(session: AsyncSession, contact_id: uuid.UUID, *, lock=False) -> Contact:
    query = select(Contact).where(Contact.id == contact_id, Contact.is_group.is_(False))
    contact = await session.scalar(query.with_for_update() if lock else query)
    if contact is None:
        raise NotFoundError
    return contact


async def _active_for(session: AsyncSession, contact_id: uuid.UUID) -> uuid.UUID | None:
    return await session.scalar(
        select(SupportTicket.id).where(
            SupportTicket.contact_id == contact_id, SupportTicket.status.in_(ACTIVE)
        )
    )


async def _owner(session: AsyncSession, member: Member, user_id: uuid.UUID | None) -> None:
    if not can_edit_tenant(member.role) and user_id not in (None, member.user_id):
        raise PermissionDeniedError("Solo el dueño o administrador puede asignar a otra persona")
    if user_id is not None and not await session.scalar(
        select(TenantMembership.id).where(
            TenantMembership.tenant_id == member.tenant_id, TenantMembership.user_id == user_id
        )
    ):
        raise InvalidInputError("El responsable debe ser miembro del negocio")


async def _conversation(
    session: AsyncSession,
    contact_id: uuid.UUID,
    conversation_id: uuid.UUID | None,
    *,
    lock=False,
) -> Conversation | None:
    if conversation_id is None:
        return None
    stmt = select(Conversation).where(
        Conversation.id == conversation_id, Conversation.contact_id == contact_id
    )
    conversation = await session.scalar(stmt.with_for_update() if lock else stmt)
    if conversation is None:
        raise InvalidInputError("La conversación no pertenece a este cliente")
    return conversation


async def _opportunity(session: AsyncSession, contact_id: uuid.UUID, opportunity_id) -> None:
    if opportunity_id is not None and not await session.scalar(
        select(SalesOpportunity.id).where(
            SalesOpportunity.id == opportunity_id, SalesOpportunity.contact_id == contact_id
        )
    ):
        raise InvalidInputError("La oportunidad no pertenece a este cliente")


def _event(
    session: AsyncSession,
    member: Member,
    ticket: SupportTicket,
    kind: str,
    *,
    body=None,
    message_id=None,
    request_id=None,
    details=None,
) -> None:
    session.add(
        SupportEvent(
            tenant_id=member.tenant_id,
            ticket_id=ticket.id,
            actor_user_id=member.user_id,
            kind=kind,
            body=body,
            message_id=message_id,
            request_id=request_id,
            details=details or {},
        )
    )
    ticket.updated_at = datetime.now(UTC)
    # El log general contiene metadatos de la acción, nunca el texto privado de una nota.
    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action=f"support.{kind}",
        entity_type="support_ticket",
        entity_id=ticket.id,
        diff={"message_id": str(message_id)} if message_id else None,
    )


async def _by_request(session, ticket, request_id):
    return await session.scalar(
        select(SupportEvent).where(
            SupportEvent.ticket_id == ticket.id,
            SupportEvent.request_id == request_id,
        )
    )


async def list_tickets(
    session: AsyncSession,
    member: Member,
    *,
    contact_id=None,
    conversation_id=None,
    status: Status | None = None,
    priority: Priority | None = None,
    category: Category | None = None,
    owner_user_id=None,
    unassigned=False,
    date_from: date | None = None,
    date_to: date | None = None,
    q="",
    limit=50,
    offset=0,
) -> TicketPage:
    stmt = _query()
    for attr, value in (
        ("contact_id", contact_id),
        ("conversation_id", conversation_id),
        ("status", status),
        ("priority", priority),
        ("category", category),
        ("owner_user_id", owner_user_id),
    ):
        if value is not None:
            stmt = stmt.where(getattr(SupportTicket, attr) == value)
    if unassigned:
        stmt = stmt.where(SupportTicket.owner_user_id.is_(None))
    if date_from and date_to and date_from > date_to:
        raise InvalidInputError("El intervalo de fechas no es válido")
    if date_from or date_to:
        tenant = await session.get_one(Tenant, member.tenant_id)
        zone = ZoneInfo(tenant.timezone or "UTC")
        if date_from:
            stmt = stmt.where(
                SupportTicket.created_at >= datetime.combine(date_from, time.min, tzinfo=zone)
            )
        if date_to:
            stmt = stmt.where(
                SupportTicket.created_at
                < datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=zone)
            )
    if q.strip():
        term = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = stmt.where(
            or_(
                *[
                    col.ilike(term, escape="\\")
                    for col in (
                        SupportTicket.subject,
                        SupportTicket.description,
                        Contact.crm_name,
                        Contact.display_name,
                        Contact.phone_e164,
                        Contact.crm_phone,
                    )
                ]
            )
        )
    rows = (
        await session.execute(
            stmt.order_by(SupportTicket.updated_at.desc(), SupportTicket.id.desc())
            .offset(offset)
            .limit(limit + 1)
        )
    ).all()
    return TicketPage(
        items=[_ticket_view(*row) for row in rows[:limit]],
        next_offset=offset + limit if len(rows) > limit else None,
    )


async def detail(
    session: AsyncSession, ticket_id: uuid.UUID, *, events_offset: int = 0
) -> TicketDetail:
    row = (await session.execute(_query().where(SupportTicket.id == ticket_id))).one_or_none()
    if row is None:
        raise NotFoundError
    ticket, contact, owner = row
    available = or_(
        (Message.content_type == ContentType.IMAGE)
        & (Message.image_expires_at > func.now())
        & Message.image_data.is_not(None),
        (Message.content_type == ContentType.AUDIO)
        & (Message.audio_expires_at > func.now())
        & Message.audio_data.is_not(None),
    )
    rows = (
        await session.execute(
            select(
                SupportEvent,
                User.full_name,
                Message.conversation_id,
                Message.status,
                Message.content_type,
                available,
            )
            .outerjoin(User, User.id == SupportEvent.actor_user_id)
            .outerjoin(Message, Message.id == SupportEvent.message_id)
            .where(SupportEvent.ticket_id == ticket_id)
            .order_by(SupportEvent.created_at.desc(), SupportEvent.id.desc())
            .offset(events_offset)
            .limit(101)
        )
    ).all()
    return TicketDetail(
        **_ticket_view(ticket, contact, owner).model_dump(),
        events=[
            EventView(
                id=e.id,
                kind=e.kind,
                actor_user_id=e.actor_user_id,
                actor_name=actor,
                body=e.body,
                details=e.details,
                message_id=e.message_id,
                conversation_id=conv,
                message_status=status,
                content_type=kind,
                media_available=bool(media),
                created_at=e.created_at,
            )
            for e, actor, conv, status, kind, media in rows[:100]
        ],
        events_next_offset=events_offset + 100 if len(rows) > 100 else None,
    )


async def create(session: AsyncSession, member: Member, body: TicketCreate) -> TicketDetail:
    # Un bloqueo por contacto serializa altas y reaperturas. El índice parcial protege también
    # ante otras rutas futuras. La clave permite repetir el POST después de un error de red.
    await _contact(session, body.contact_id, lock=True)
    previous = await session.scalar(
        select(SupportTicket).where(SupportTicket.request_id == body.request_id)
    )
    if previous is not None:
        if previous.contact_id != body.contact_id or previous.created_by != member.user_id:
            raise ConflictError("La clave de creación ya está en uso")
        return await detail(session, previous.id)
    if await _active_for(session, body.contact_id):
        raise ConflictError(
            "Este cliente ya tiene un ticket activo. Abre ese caso para continuarlo."
        )
    await _owner(session, member, body.owner_user_id)
    await _conversation(session, body.contact_id, body.conversation_id)
    await _opportunity(session, body.contact_id, body.opportunity_id)
    ticket = SupportTicket(
        tenant_id=member.tenant_id,
        created_by=member.user_id,
        **body.model_dump(),
        status="new",
    )
    session.add(ticket)
    await session.flush()
    _event(
        session,
        member,
        ticket,
        "created",
        details={
            "status": ticket.status,
            "priority": ticket.priority,
            "owner_user_id": str(ticket.owner_user_id) if ticket.owner_user_id else None,
        },
    )
    await session.flush()
    return await detail(session, ticket.id)


def _serial(value):
    return str(value) if isinstance(value, uuid.UUID) else value


async def patch(
    session: AsyncSession,
    member: Member,
    ticket_id: uuid.UUID,
    body: TicketPatch,
) -> TicketDetail:
    ticket = await ticket_for(session, ticket_id, lock=True)
    if ticket.updated_at != body.expected_updated_at:
        raise ConflictError("Otra persona actualizó este ticket. Recarga antes de guardar.")
    changes = body.model_dump(exclude_unset=True, exclude={"expected_updated_at"})
    if any(
        changes.get(k, True) is None
        for k in ("subject", "description", "category", "priority", "status")
    ):
        raise InvalidInputError(
            "Asunto, descripción, categoría, prioridad y estado son obligatorios"
        )
    if "owner_user_id" in changes:
        if (
            not can_edit_tenant(member.role)
            and changes["owner_user_id"] is None
            and ticket.owner_user_id not in (None, member.user_id)
        ):
            raise PermissionDeniedError("No puedes quitar la asignación de otro asesor")
        if (
            not can_edit_tenant(member.role)
            and ticket.owner_user_id not in (None, member.user_id)
            and changes["owner_user_id"] != ticket.owner_user_id
        ):
            raise PermissionDeniedError("Este ticket ya tiene responsable")
        await _owner(session, member, changes["owner_user_id"])
    if "conversation_id" in changes:
        await _conversation(session, ticket.contact_id, changes["conversation_id"])
    if "opportunity_id" in changes:
        await _opportunity(session, ticket.contact_id, changes["opportunity_id"])
    if "status" in changes:
        validate_transition(ticket.status, changes["status"])
        if ticket.status not in ACTIVE and changes["status"] in ACTIVE:
            await _contact(session, ticket.contact_id, lock=True)
            if await _active_for(session, ticket.contact_id):
                raise ConflictError("Este cliente ya tiene otro ticket activo")
            ticket.resolved_at = ticket.closed_at = None
        if changes["status"] != ticket.status:
            if changes["status"] == "resolved":
                ticket.resolved_at = datetime.now(UTC)
            if changes["status"] == "closed":
                ticket.closed_at = datetime.now(UTC)
    diff = {}
    for k, value in changes.items():
        prev = getattr(ticket, k)
        if prev != value:
            diff[k] = [_serial(prev), _serial(value)]
            setattr(ticket, k, value)
    if diff:
        _event(session, member, ticket, "updated", details=diff)
    await session.flush()
    return await detail(session, ticket.id)


async def note(session: AsyncSession, member: Member, ticket_id, body: TextAction) -> TicketDetail:
    ticket = await ticket_for(session, ticket_id, lock=True)
    existing = await _by_request(session, ticket, body.request_id)
    if existing is not None:
        if existing.kind != "note" or existing.body != body.text:
            raise ConflictError("La clave de operación ya está en uso")
    else:
        _event(session, member, ticket, "note", body=body.text, request_id=body.request_id)
    await session.flush()
    return await detail(session, ticket.id)


async def attach(
    session: AsyncSession,
    member: Member,
    ticket_id,
    body: AttachmentInput,
) -> TicketDetail:
    ticket = await ticket_for(session, ticket_id, lock=True)
    existing = await _by_request(session, ticket, body.request_id)
    if existing is not None:
        if existing.kind != "attachment" or existing.message_id != body.message_id:
            raise ConflictError("La clave de operación ya está en uso")
        return await detail(session, ticket.id)
    valid = await session.scalar(
        select(Message.id)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(
            Message.id == body.message_id,
            Conversation.contact_id == ticket.contact_id,
            or_(
                (Message.content_type == ContentType.IMAGE)
                & (Message.image_expires_at > func.now())
                & Message.image_data.is_not(None),
                (Message.content_type == ContentType.AUDIO)
                & (Message.audio_expires_at > func.now())
                & Message.audio_data.is_not(None),
            ),
        )
    )
    if not valid:
        raise InvalidInputError("El adjunto ya no está disponible o no pertenece al cliente")
    duplicate = await session.scalar(
        select(SupportEvent.id).where(
            SupportEvent.ticket_id == ticket.id,
            SupportEvent.kind == "attachment",
            SupportEvent.message_id == body.message_id,
        )
    )
    if duplicate is None:
        _event(session, member, ticket, "attachment", message_id=valid, request_id=body.request_id)
    await session.flush()
    return await detail(session, ticket.id)


class ReplyResult(BaseModel):
    message_id: uuid.UUID
    conversation_id: uuid.UUID
    queued_now: bool


async def reply(
    session: AsyncSession,
    member: Member,
    ticket_id,
    body: TextAction,
) -> ReplyResult:
    ticket = await ticket_for(session, ticket_id, lock=True)
    existing = await _by_request(session, ticket, body.request_id)
    if existing is not None:
        message = await session.get(Message, existing.message_id) if existing.message_id else None
        if existing.kind != "reply" or not message or message.text != body.text:
            raise ConflictError("La clave de operación ya está en uso")
        return ReplyResult(
            message_id=message.id, conversation_id=message.conversation_id, queued_now=False
        )
    if ticket.status not in ACTIVE or ticket.conversation_id is None:
        raise ConflictError(
            "Se necesita un ticket activo y una conversación abierta para responder"
        )
    conversation = await _conversation(session, ticket.contact_id, ticket.conversation_id)
    assert conversation is not None
    message_id = await inbox.queue_panel_reply(session, member, conversation.id, body.text)
    _event(session, member, ticket, "reply", message_id=message_id, request_id=body.request_id)
    return ReplyResult(message_id=message_id, conversation_id=conversation.id, queued_now=True)


async def escalate(
    session: AsyncSession, member: Member, ticket: SupportTicket, reason: str
) -> None:
    if ticket.status not in ACTIVE:
        raise ConflictError("Reabre el caso antes de escalarlo")
    previous = ticket.status
    ticket.status = "waiting_team"
    conversation = await _conversation(
        session, ticket.contact_id, ticket.conversation_id, lock=True
    )
    if conversation and conversation.status == ConversationStatus.OPEN:
        if conversation.mode == ConversationMode.BOT:
            inbox._change_mode(
                session, conversation, ConversationMode.HUMAN, HandoffReason.PANEL, member
            )
        conversation.needs_followup = True
    _event(
        session,
        member,
        ticket,
        "escalated",
        details={
            "reason": reason,
            "status": [previous, ticket.status],
        },
    )
