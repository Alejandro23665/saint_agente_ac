"""Fichas y seguimiento comercial sobre los contactos de Saint."""

import json
import re
import uuid
from datetime import UTC, date, datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
)
from sqlalchemy import delete, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Contact,
    Conversation,
    CRMActivity,
    CRMContactTag,
    CRMField,
    CRMTag,
    TenantMembership,
)
from app.models.enums import Channel, ConversationStatus
from app.services import audit
from app.services.members import (
    ConflictError,
    InvalidInputError,
    Member,
    NotFoundError,
    PermissionDeniedError,
    can_edit_tenant,
)
from app.services.outbound import jid_for_phone

SalesStatus = Literal["lead", "customer", "inactive"]
FieldKind = Literal["text", "number", "date", "boolean"]
ActivityKind = Literal["note", "task"]
Consent = Literal["unknown", "granted", "withdrawn"]
AutomationSource = Literal["agent", "rule", "system"]


def no_null_byte(value: str) -> str:
    if "\x00" in value:
        raise ValueError("El texto contiene un carácter no válido")
    return value


SafeText = Annotated[str, AfterValidator(no_null_byte)]
CustomValue = SafeText | int | float | bool | None
Name = Annotated[SafeText, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Label = Annotated[SafeText, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Place = Annotated[SafeText, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Evidence = Annotated[
    SafeText, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)
]
Body = Annotated[SafeText, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class CustomerPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name | None = None
    phone: str | None = Field(default=None, max_length=32)
    email: SafeText | None = Field(default=None, max_length=254)
    company: Name | None = None
    location: Place | None = None
    status: SalesStatus | None = None
    owner_user_id: uuid.UUID | None = None
    preferred_channel: Channel | None = None
    consent: Literal["granted", "withdrawn"] | None = None
    consent_evidence: Evidence | None = None
    ai_context_allowed: bool | None = None
    tag_ids: list[uuid.UUID] | None = Field(default=None, max_length=40)
    values: dict[uuid.UUID, CustomValue] | None = Field(default=None, max_length=50)

    @field_validator("phone")
    @classmethod
    def clean_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        number = re.sub(r"[\s().-]", "", value)
        if not re.fullmatch(r"\+[1-9][0-9]{7,14}", number):
            raise ValueError("Escribe un teléfono internacional con + y código de país")
        return number

    @field_validator("email")
    @classmethod
    def clean_email(cls, value: str | None) -> str | None:
        if value is None:
            return None
        address = value.strip().lower()
        if not re.fullmatch(r"[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+", address):
            raise ValueError("Escribe una dirección de correo válida")
        return address


class CustomerCreate(CustomerPatch):
    name: Name
    origin: Literal["manual", "whatsapp"] = "manual"


class TagInput(BaseModel):
    name: Label


class FieldInput(TagInput):
    kind: FieldKind


class FieldUpdate(TagInput):
    is_active: bool


class ActivityInput(BaseModel):
    kind: ActivityKind
    body: Body
    due_on: date | None = None


class TaskUpdate(BaseModel):
    completed: bool


class TagView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str


class FieldView(TagView):
    kind: FieldKind
    is_active: bool


class ActivityView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    kind: ActivityKind
    body: str
    due_on: date | None
    completed_at: datetime | None
    created_at: datetime
    created_by: uuid.UUID | None


class CustomerCard(BaseModel):
    id: uuid.UUID
    name: str | None
    phone: str | None
    email: str | None
    company: str | None
    origin: Literal["manual", "whatsapp", "instagram"]
    status: SalesStatus
    owner_user_id: uuid.UUID | None
    last_seen_at: datetime | None


class Duplicate(BaseModel):
    customer: CustomerCard
    matches: list[Literal["phone", "email"]]


class Customer(CustomerCard):
    location: str | None
    first_seen_at: datetime
    consent: Consent
    consent_at: datetime | None
    consent_evidence: str | None
    preferred_channel: Channel | None
    ai_context_allowed: bool
    tags: list[TagView]
    values: dict[str, CustomValue]
    duplicates: list[Duplicate]


class HistoryView(BaseModel):
    id: uuid.UUID
    status: ConversationStatus
    last_message_at: datetime | None
    created_at: datetime


def require_manager(member: Member) -> None:
    if not can_edit_tenant(member.role):
        raise PermissionDeniedError("Solo un administrador puede cambiar esta configuración")


def _audit(session: AsyncSession, member: Member, action: str, target: uuid.UUID, **diff) -> None:
    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action=f"crm.{action}",
        entity_type="contact",
        entity_id=target,
        diff=diff,
    )


async def find_contact(session: AsyncSession, contact_id: uuid.UUID, *, lock=False) -> Contact:
    query = select(Contact).where(Contact.id == contact_id, Contact.is_group.is_(False))
    contact = await session.scalar(query.with_for_update() if lock else query)
    if contact is None:
        raise NotFoundError
    return contact


def _card(contact: Contact) -> CustomerCard:
    return CustomerCard(
        id=contact.id,
        name=contact.crm_name or contact.display_name,
        phone=contact.crm_phone or contact.phone_e164,
        email=contact.email,
        company=contact.company,
        origin=contact.channel.value if contact.channel else "manual",
        status=contact.sales_status,
        owner_user_id=contact.owner_user_id,
        last_seen_at=contact.last_seen_at,
    )


async def customers(
    session: AsyncSession,
    *,
    q: str,
    status: SalesStatus | None,
    origin: str | None,
    owner: uuid.UUID | None,
    tag: uuid.UUID | None,
    after: uuid.UUID | None,
    limit: int,
) -> tuple[list[CustomerCard], uuid.UUID | None]:
    query = select(Contact).where(Contact.is_group.is_(False))
    if q.strip():
        escaped = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        query = query.where(
            or_(
                *(
                    column.ilike(f"%{escaped}%", escape="\\")
                    for column in (
                        Contact.crm_name,
                        Contact.display_name,
                        Contact.crm_phone,
                        Contact.phone_e164,
                        Contact.email,
                        Contact.company,
                    )
                )
            )
        )
    if status:
        query = query.where(Contact.sales_status == status)
    if origin:
        query = query.where(Contact.channel == (None if origin == "manual" else origin))
    if owner:
        query = query.where(Contact.owner_user_id == owner)
    if tag:
        query = query.where(
            Contact.id.in_(select(CRMContactTag.contact_id).where(CRMContactTag.tag_id == tag))
        )
    if after:
        query = query.where(Contact.id < after)
    rows = list(await session.scalars(query.order_by(Contact.id.desc()).limit(limit + 1)))
    return [_card(row) for row in rows[:limit]], rows[limit - 1].id if len(rows) > limit else None


async def customer_detail(session: AsyncSession, contact: Contact) -> Customer:
    tags = await session.scalars(
        select(CRMTag)
        .join(CRMContactTag, CRMContactTag.tag_id == CRMTag.id)
        .where(CRMContactTag.contact_id == contact.id)
        .order_by(CRMTag.name)
    )
    card = _card(contact)
    duplicates: list[Duplicate] = []
    clauses = []
    if card.phone:
        clauses.extend([Contact.crm_phone == card.phone, Contact.phone_e164 == card.phone])
    if card.email:
        clauses.append(Contact.email == card.email)
    if clauses:
        rows = await session.scalars(
            select(Contact)
            .where(
                Contact.id != contact.id,
                Contact.is_group.is_(False),
                or_(*clauses),
            )
            .order_by(Contact.last_seen_at.desc().nulls_last(), Contact.id.desc())
            .limit(10)
        )
        for row in rows:
            matches = []
            if card.phone and card.phone in (row.crm_phone, row.phone_e164):
                matches.append("phone")
            if card.email and row.email == card.email:
                matches.append("email")
            duplicates.append(Duplicate(customer=_card(row), matches=matches))
    consent: Consent = (
        "withdrawn" if contact.opted_out_at else "granted" if contact.opted_in_at else "unknown"
    )
    return Customer(
        **card.model_dump(),
        location=contact.location,
        first_seen_at=contact.first_seen_at,
        consent=consent,
        consent_at=contact.opted_out_at or contact.opted_in_at,
        consent_evidence=contact.consent_evidence,
        preferred_channel=contact.preferred_channel,
        ai_context_allowed=contact.ai_context_allowed,
        tags=list(tags),
        values=contact.crm_values,
        duplicates=duplicates,
    )


def _validate_value(field: CRMField, value: CustomValue) -> CustomValue:
    if value is None:
        return None
    if field.kind == "text" and isinstance(value, str) and len(value) <= 400:
        return value.strip() or None
    if field.kind == "number" and type(value) in (int, float) and abs(value) <= 1e15:
        return value
    if field.kind == "boolean" and type(value) is bool:
        return value
    if (
        field.kind == "date"
        and isinstance(value, str)
        and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value)
    ):
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            pass
    raise InvalidInputError(f"Revisa el valor del campo «{field.name}»")


async def _replace_tags(session: AsyncSession, contact: Contact, tag_ids: list[uuid.UUID]) -> None:
    ids = set(tag_ids)
    known = set(await session.scalars(select(CRMTag.id).where(CRMTag.id.in_(ids))))
    if known != ids:
        raise InvalidInputError("Hay etiquetas que no pertenecen al negocio")
    await session.execute(
        delete(CRMContactTag).where(
            CRMContactTag.contact_id == contact.id,
            CRMContactTag.tag_id.not_in(ids),
        )
    )
    if ids:
        await session.execute(
            insert(CRMContactTag)
            .values(
                [
                    {"tenant_id": contact.tenant_id, "contact_id": contact.id, "tag_id": tag_id}
                    for tag_id in ids
                ]
            )
            .on_conflict_do_nothing()
        )


async def _patch_values(
    session: AsyncSession,
    contact: Contact,
    values: dict[uuid.UUID, CustomValue],
) -> None:
    fields = {
        field.id: field
        for field in await session.scalars(
            select(CRMField).where(CRMField.id.in_(values), CRMField.is_active.is_(True))
        )
    }
    if fields.keys() != values.keys():
        raise InvalidInputError("Hay campos inactivos o ajenos al negocio")
    saved = dict(contact.crm_values)
    for field_id, value in values.items():
        parsed = _validate_value(fields[field_id], value)
        if parsed is None:
            saved.pop(str(field_id), None)
        else:
            saved[str(field_id)] = parsed
    contact.crm_values = saved


def _record_consent(
    session: AsyncSession,
    member: Member,
    contact: Contact,
    consent: str,
    evidence: str | None,
) -> None:
    if consent == "granted" and not evidence:
        raise InvalidInputError("Indica cómo autorizó el cliente las comunicaciones")
    now = datetime.now(UTC)
    contact.opted_out_at = now if consent == "withdrawn" else None
    contact.opted_in_at = now if consent == "granted" else None
    contact.communication_updated_at = now
    contact.communication_message_id = None
    contact.consent_evidence = evidence
    _audit(session, member, "consent", contact.id, consent=consent, source="panel")


async def save_customer(
    session: AsyncSession,
    member: Member,
    body: CustomerPatch,
    contact_id: uuid.UUID | None = None,
) -> Customer:
    changes = body.model_dump(exclude_unset=True, exclude={"origin"})
    admin_fields = {"owner_user_id", "consent", "ai_context_allowed", "consent_evidence"}
    if changes.keys() & admin_fields:
        require_manager(member)
    if "consent_evidence" in changes and not changes.get("consent"):
        raise InvalidInputError("Selecciona la decisión de consentimiento correspondiente")
    if "status" in changes and changes["status"] is None:
        raise InvalidInputError("Selecciona un estado comercial")
    if "ai_context_allowed" in changes and changes["ai_context_allowed"] is None:
        raise InvalidInputError("Indica si el agente puede usar los datos básicos")
    owner_id = changes.get("owner_user_id")
    if owner_id:
        membership = await session.scalar(
            select(TenantMembership.user_id)
            .where(
                TenantMembership.tenant_id == member.tenant_id,
                TenantMembership.user_id == owner_id,
            )
            .with_for_update()
        )
        if membership is None:
            raise InvalidInputError("Selecciona un miembro activo del negocio")
    if isinstance(body, CustomerCreate):
        if body.origin == "whatsapp" and not body.phone:
            raise InvalidInputError("El teléfono es necesario para una ficha de WhatsApp")
        address = jid_for_phone(body.phone) if body.origin == "whatsapp" else None
        contact_id = await session.scalar(
            insert(Contact)
            .values(
                tenant_id=member.tenant_id,
                channel=Channel.WHATSAPP if address else None,
                external_id=address,
                phone_e164=body.phone if address else None,
            )
            .on_conflict_do_nothing(index_elements=["tenant_id", "channel", "external_id"])
            .returning(Contact.id)
        )
        if contact_id is None:
            raise ConflictError("Ya existe una ficha para ese número de WhatsApp")
    contact = await find_contact(session, contact_id, lock=True)
    if contact.channel is None and "name" in changes and changes["name"] is None:
        raise InvalidInputError("La ficha manual requiere un nombre")
    for input_key, column in {
        "name": "crm_name",
        "phone": "crm_phone",
        "email": "email",
        "company": "company",
        "location": "location",
        "status": "sales_status",
        "owner_user_id": "owner_user_id",
        "preferred_channel": "preferred_channel",
        "ai_context_allowed": "ai_context_allowed",
    }.items():
        if input_key in changes:
            setattr(contact, column, changes[input_key])
    if changes.get("consent"):
        _record_consent(
            session,
            member,
            contact,
            changes["consent"],
            changes.get("consent_evidence"),
        )
        if changes["consent"] == "withdrawn":
            from app.services import followups

            await followups.cancel_for_contact(
                session, contact.id, "contact_opted_out", actor_user_id=member.user_id
            )
    if body.tag_ids is not None:
        await _replace_tags(session, contact, body.tag_ids)
    if body.values is not None:
        await _patch_values(session, contact, body.values)
    if changes:
        _audit(
            session,
            member,
            "create" if isinstance(body, CustomerCreate) else "update",
            contact.id,
            fields=sorted(changes.keys() - {"consent_evidence"}),
        )
    await session.flush()
    return await customer_detail(session, contact)


async def add_activity(
    session: AsyncSession,
    member: Member,
    contact_id: uuid.UUID,
    body: ActivityInput,
) -> CRMActivity:
    await find_contact(session, contact_id)
    if (body.kind == "task") != (body.due_on is not None):
        raise InvalidInputError("Las tareas requieren una fecha de vencimiento")
    activity = CRMActivity(
        tenant_id=member.tenant_id,
        contact_id=contact_id,
        kind=body.kind,
        body=body.body,
        due_on=body.due_on,
        created_by=member.user_id,
    )
    session.add(activity)
    await session.flush()
    _audit(session, member, f"{body.kind}.create", contact_id, activity_id=str(activity.id))
    return activity


async def toggle_task(
    session: AsyncSession,
    member: Member,
    contact_id: uuid.UUID,
    activity_id: uuid.UUID,
    body: TaskUpdate,
) -> CRMActivity:
    activity = await session.scalar(
        select(CRMActivity)
        .where(
            CRMActivity.id == activity_id,
            CRMActivity.contact_id == contact_id,
            CRMActivity.kind == "task",
        )
        .with_for_update()
    )
    if activity is None:
        raise NotFoundError
    if (activity.completed_at is not None) != body.completed:
        activity.completed_at = datetime.now(UTC) if body.completed else None
        _audit(
            session,
            member,
            "task.status",
            contact_id,
            activity_id=str(activity_id),
            completed=body.completed,
        )
        await session.flush()
    return activity


async def agent_context(session: AsyncSession, conversation: Conversation) -> str | None:
    contact = await session.scalar(
        select(Contact).where(
            Contact.id == conversation.contact_id,
            Contact.tenant_id == conversation.tenant_id,
            Contact.ai_context_allowed.is_(True),
            Contact.is_group.is_(False),
        )
    )
    if not contact:
        return None
    name = contact.crm_name or contact.display_name or ""
    first_name, _, _ = name.strip().partition(" ")
    values = {"nombre": first_name[:60], "empresa": (contact.company or "")[:120]}
    data = {key: value for key, value in values.items() if value}
    if not data:
        return None
    payload = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e")
    return f"<datos_cliente>{payload}</datos_cliente>"


class AutomatedCustomerPatch(BaseModel):
    """Subconjunto autorizado de campos que puede actualizar un servicio automático (agente/regla).

    Excluye explícitamente consentimiento, evidencia y ai_context_allowed para impedir que una
    automatización altere permisos legales o de privacidad.
    """

    model_config = ConfigDict(extra="forbid")

    name: Name | None = None
    phone: str | None = Field(default=None, max_length=32)
    email: SafeText | None = Field(default=None, max_length=254)
    company: Name | None = None
    location: Place | None = None
    status: SalesStatus | None = None
    owner_user_id: uuid.UUID | None = None
    preferred_channel: Channel | None = None
    add_tag_ids: list[uuid.UUID] | None = Field(default=None, max_length=20)
    remove_tag_ids: list[uuid.UUID] | None = Field(default=None, max_length=20)
    values: dict[uuid.UUID, CustomValue] | None = Field(default=None, max_length=50)

    @field_validator("phone")
    @classmethod
    def clean_phone(cls, value: str | None) -> str | None:
        return CustomerPatch.clean_phone(value)

    @field_validator("email")
    @classmethod
    def clean_email(cls, value: str | None) -> str | None:
        return CustomerPatch.clean_email(value)


async def apply_automated_update(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    contact_id: uuid.UUID,
    body: AutomatedCustomerPatch,
    *,
    source: AutomationSource,
    reason: str | None = None,
    overwrite_existing: bool = False,
) -> Customer:
    """Actualiza datos autorizados de una ficha desde el agente o el motor de reglas.

    Cuando overwrite_existing es False (por defecto), preserva los datos confirmados que ya
    existan en la ficha y solo completa campos vacíos. Toda modificación queda en audit_logs.
    """
    changes = body.model_dump(exclude_unset=True)
    if "status" in changes and changes["status"] is None:
        raise InvalidInputError("Selecciona un estado comercial")
    owner_id = changes.get("owner_user_id")
    if owner_id:
        membership = await session.scalar(
            select(TenantMembership.user_id)
            .where(
                TenantMembership.tenant_id == tenant_id,
                TenantMembership.user_id == owner_id,
            )
            .with_for_update()
        )
        if membership is None:
            raise InvalidInputError("Selecciona un miembro activo del negocio")
    contact = await find_contact(session, contact_id, lock=True)
    if contact.tenant_id != tenant_id:
        raise NotFoundError

    applied: list[str] = []
    field_map = {
        "name": "crm_name",
        "phone": "crm_phone",
        "email": "email",
        "company": "company",
        "location": "location",
        "status": "sales_status",
        "owner_user_id": "owner_user_id",
        "preferred_channel": "preferred_channel",
    }
    protected_if_present = {"crm_name", "crm_phone", "email", "company", "location"}
    for input_key, column in field_map.items():
        if input_key not in changes:
            continue
        new_value = changes[input_key]
        current_value = getattr(contact, column)
        if not overwrite_existing and column in protected_if_present and current_value is not None:
            continue
        if current_value != new_value:
            setattr(contact, column, new_value)
            applied.append(input_key)

    if body.add_tag_ids:
        add_ids = set(body.add_tag_ids)
        known = set(await session.scalars(select(CRMTag.id).where(CRMTag.id.in_(add_ids))))
        if known != add_ids:
            raise InvalidInputError("Hay etiquetas que no pertenecen al negocio")
        await session.execute(
            insert(CRMContactTag)
            .values(
                [
                    {"tenant_id": contact.tenant_id, "contact_id": contact.id, "tag_id": tag_id}
                    for tag_id in add_ids
                ]
            )
            .on_conflict_do_nothing()
        )
        applied.append("add_tag_ids")

    if body.remove_tag_ids:
        remove_ids = set(body.remove_tag_ids)
        await session.execute(
            delete(CRMContactTag).where(
                CRMContactTag.contact_id == contact.id,
                CRMContactTag.tag_id.in_(remove_ids),
            )
        )
        applied.append("remove_tag_ids")

    if body.values is not None:
        filtered = (
            body.values
            if overwrite_existing
            else {
                fid: val
                for fid, val in body.values.items()
                if str(fid) not in contact.crm_values or contact.crm_values.get(str(fid)) is None
            }
        )
        if filtered:
            await _patch_values(session, contact, filtered)
            applied.append("values")

    if applied:
        diff: dict[str, object] = {"source": source, "fields": sorted(applied)}
        if reason:
            diff["reason"] = reason[:240]
        audit.record(
            session,
            tenant_id=tenant_id,
            actor_user_id=None,
            action="crm.auto.update",
            entity_type="contact",
            entity_id=contact.id,
            diff=diff,
        )
    await session.flush()
    return await customer_detail(session, contact)


async def add_automated_activity(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    contact_id: uuid.UUID,
    body: ActivityInput,
    *,
    source: AutomationSource,
    reason: str | None = None,
) -> CRMActivity:
    """Crea una nota o tarea desde un servicio automático y registra la auditoría."""
    contact = await find_contact(session, contact_id)
    if contact.tenant_id != tenant_id:
        raise NotFoundError
    if (body.kind == "task") != (body.due_on is not None):
        raise InvalidInputError("Las tareas requieren una fecha de vencimiento")
    activity = CRMActivity(
        tenant_id=tenant_id,
        contact_id=contact_id,
        kind=body.kind,
        body=body.body,
        due_on=body.due_on,
        created_by=None,
    )
    session.add(activity)
    await session.flush()
    diff: dict[str, object] = {"source": source, "activity_id": str(activity.id)}
    if reason:
        diff["reason"] = reason[:240]
    audit.record(
        session,
        tenant_id=tenant_id,
        actor_user_id=None,
        action=f"crm.auto.{body.kind}.create",
        entity_type="contact",
        entity_id=contact_id,
        diff=diff,
    )
    return activity
