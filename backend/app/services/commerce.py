"""Servicio de cotizaciones versionadas y pedidos operativos (Fase 2 · Módulo 06).

Restricciones:
- Las cotizaciones NO son facturas fiscales (se advierte en la vista imprimible).
- Convertir una cotización en pedido o avanzar su estado operativo NUNCA confirma un pago.
- El borrador asistido por agente solo usa ítems y precios reales del catálogo, sin inventar
  impuestos, descuentos ni disponibilidad, y exige aprobación humana antes de emitirse.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    CatalogItem,
    Contact,
    Conversation,
    Quote,
    QuoteItem,
    QuoteVersion,
    SalesOpportunity,
    SalesOrder,
    Tenant,
)
from app.services import audit, crm
from app.services.members import (
    ConflictError,
    InvalidInputError,
    Member,
    NotFoundError,
)

QuoteStatus = Literal["draft", "sent", "accepted", "rejected", "expired", "cancelled"]
OrderStatus = Literal["pending", "confirmed", "in_progress", "ready", "delivered", "cancelled"]

TitleText = Annotated[
    crm.SafeText, StringConstraints(strip_whitespace=True, min_length=1, max_length=140)
]
NoteText = Annotated[
    crm.SafeText, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
]
NON_FISCAL_DISCLAIMER = (
    "Documento informativo: esta cotización comercial NO constituye una factura fiscal "
    "ni confirma la recepción de un pago."
)
TWO_PLACES = Decimal("0.01")


def _q2(val: Decimal) -> Decimal:
    return val.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def _contact_label(contact: Contact) -> str:
    return (
        contact.crm_name
        or contact.display_name
        or contact.phone_e164
        or contact.external_id
        or "Cliente"
    )


class QuoteItemInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    catalog_item_id: uuid.UUID | None = None
    name: TitleText | None = None
    description: NoteText | None = None
    quantity: Decimal = Field(default=Decimal("1"), gt=0, le=Decimal("100000"))
    unit_price: Decimal | None = Field(default=None, ge=0, le=Decimal("999999999"))
    discount_amount: Decimal = Field(default=Decimal("0"), ge=0, le=Decimal("999999999"))


class QuoteCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contact_id: uuid.UUID
    opportunity_id: uuid.UUID | None = None
    conversation_id: uuid.UUID | None = None
    title: TitleText
    currency: str = "USD"
    discount_amount: Decimal = Field(default=Decimal("0"), ge=0, le=Decimal("999999999"))
    tax_rate: Decimal = Field(default=Decimal("0"), ge=0, le=Decimal("100"))
    valid_until: date | None = None
    notes: NoteText | None = None
    requires_human_approval: bool = True
    items: list[QuoteItemInput] = Field(min_length=1, max_length=100)

    @field_validator("currency")
    @classmethod
    def check_currency(cls, value: str) -> str:
        clean = value.strip().upper()
        if len(clean) != 3 or not clean.isalpha():
            raise ValueError("La moneda debe ser un código ISO de 3 letras (ej. USD, VES, EUR)")
        return clean


class QuoteUpdateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: TitleText | None = None
    currency: str | None = None
    discount_amount: Decimal | None = Field(default=None, ge=0, le=Decimal("999999999"))
    tax_rate: Decimal | None = Field(default=None, ge=0, le=Decimal("100"))
    valid_until: date | None = None
    notes: NoteText | None = None
    requires_human_approval: bool | None = None
    items: list[QuoteItemInput] | None = Field(default=None, min_length=1, max_length=100)

    @field_validator("currency")
    @classmethod
    def check_currency(cls, value: str | None) -> str | None:
        if value is None:
            return None
        clean = value.strip().upper()
        if len(clean) != 3 or not clean.isalpha():
            raise ValueError("La moneda debe ser un código ISO de 3 letras (ej. USD, VES, EUR)")
        return clean


class QuoteStatusInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: QuoteStatus


class OrderFromQuoteInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operational_notes: NoteText | None = None


class OrderUpdateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: OrderStatus | None = None
    operational_notes: NoteText | None = None


class QuoteItemView(BaseModel):
    id: uuid.UUID
    catalog_item_id: uuid.UUID | None
    position: int
    name: str
    description: str | None
    quantity: Decimal
    unit_price: Decimal
    discount_amount: Decimal
    line_total: Decimal


class QuoteVersionView(BaseModel):
    id: uuid.UUID
    version: int
    snapshot: dict[str, Any]
    created_by: uuid.UUID | None
    created_at: datetime


class QuoteView(BaseModel):
    id: uuid.UUID
    quote_number: str
    contact_id: uuid.UUID
    contact_name: str
    opportunity_id: uuid.UUID | None
    opportunity_title: str | None
    conversation_id: uuid.UUID | None
    title: str
    status: QuoteStatus
    version: int
    currency: str
    subtotal: Decimal
    discount_amount: Decimal
    tax_rate: Decimal
    tax_amount: Decimal
    total: Decimal
    valid_until: date | None
    notes: str | None
    requires_human_approval: bool
    approved_by: uuid.UUID | None
    approved_at: datetime | None
    sent_by: uuid.UUID | None
    sent_at: datetime | None
    source: Literal["panel", "agent"]
    order_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class QuoteDetailView(QuoteView):
    items: list[QuoteItemView]
    versions: list[QuoteVersionView]
    tenant_name: str
    contact_phone: str | None
    contact_email: str | None
    disclaimer: str = NON_FISCAL_DISCLAIMER


class OrderView(BaseModel):
    id: uuid.UUID
    order_number: str
    quote_id: uuid.UUID | None
    quote_number: str | None
    contact_id: uuid.UUID
    contact_name: str
    opportunity_id: uuid.UUID | None
    opportunity_title: str | None
    conversation_id: uuid.UUID | None
    status: OrderStatus
    currency: str
    subtotal: Decimal
    discount_amount: Decimal
    tax_amount: Decimal
    total: Decimal
    items_snapshot: list[dict[str, Any]]
    operational_notes: str | None
    payment_confirmed: bool
    created_at: datetime
    updated_at: datetime


async def _next_code(session: AsyncSession, model: type[Quote] | type[SalesOrder], prefix: str):
    count = int(await session.scalar(select(func.count(model.id))) or 0)
    year = datetime.now(UTC).year
    return f"{prefix}-{year}-{count + 1:04d}"


async def _resolve_items(
    session: AsyncSession,
    raw_items: list[QuoteItemInput],
    *,
    strict_catalog_only: bool = False,
) -> tuple[list[dict[str, Any]], Decimal]:
    resolved: list[dict[str, Any]] = []
    subtotal = Decimal("0.00")

    for idx, item in enumerate(raw_items):
        cat: CatalogItem | None = None
        if item.catalog_item_id is not None:
            cat = await session.get(CatalogItem, item.catalog_item_id)
            if cat is None:
                raise NotFoundError("No encontramos ese producto o servicio en el catálogo")
        elif strict_catalog_only:
            raise InvalidInputError(
                "El borrador asistido solo puede incluir ítems comprobados del catálogo"
            )

        name = item.name or (cat.name if cat else None)
        if not name:
            raise InvalidInputError(f"La línea {idx + 1} requiere un nombre o ítem del catálogo")

        if strict_catalog_only:
            if cat is None or cat.price is None:
                raise InvalidInputError(
                    "El ítem del catálogo no tiene precio configurado; no se puede inventar"
                )
            unit_price = _q2(Decimal(cat.price))
            discount = Decimal("0.00")
        else:
            raw_price = item.unit_price if item.unit_price is not None else (
                Decimal(cat.price) if cat and cat.price is not None else None
            )
            if raw_price is None:
                raise InvalidInputError(f"Indica un precio unitario para '{name}'")
            unit_price = _q2(raw_price)
            discount = _q2(item.discount_amount)

        qty = _q2(item.quantity)
        gross = _q2(qty * unit_price)
        if discount > gross:
            raise InvalidInputError(
                f"El descuento de '{name}' no puede superar su subtotal ({gross})"
            )
        line_total = _q2(gross - discount)
        subtotal = _q2(subtotal + line_total)
        resolved.append(
            {
                "catalog_item_id": cat.id if cat else None,
                "position": idx,
                "name": name,
                "description": item.description or (cat.description if cat else None),
                "quantity": qty,
                "unit_price": unit_price,
                "discount_amount": discount,
                "line_total": line_total,
            }
        )
    return resolved, subtotal


def _compute_totals(
    subtotal: Decimal, discount_amount: Decimal, tax_rate: Decimal
) -> tuple[Decimal, Decimal, Decimal]:
    disc = _q2(discount_amount)
    if disc > subtotal:
        raise InvalidInputError("El descuento general no puede superar el subtotal")
    taxable = _q2(subtotal - disc)
    tax = _q2((taxable * tax_rate) / Decimal("100"))
    total = _q2(taxable + tax)
    return disc, tax, total


def _snapshot_payload(quote: Quote, items: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "title": quote.title,
        "status": quote.status,
        "currency": quote.currency,
        "subtotal": str(quote.subtotal),
        "discount_amount": str(quote.discount_amount),
        "tax_rate": str(quote.tax_rate),
        "tax_amount": str(quote.tax_amount),
        "total": str(quote.total),
        "valid_until": quote.valid_until.isoformat() if quote.valid_until else None,
        "notes": quote.notes,
        "items": [
            {
                "catalog_item_id": str(i["catalog_item_id"]) if i["catalog_item_id"] else None,
                "name": i["name"],
                "description": i["description"],
                "quantity": str(i["quantity"]),
                "unit_price": str(i["unit_price"]),
                "discount_amount": str(i["discount_amount"]),
                "line_total": str(i["line_total"]),
            }
            for i in items
        ],
    }


async def _serialize_quotes(session: AsyncSession, quotes: list[Quote]) -> list[QuoteView]:
    if not quotes:
        return []
    q_ids = [q.id for q in quotes]
    c_ids = {q.contact_id for q in quotes}
    o_ids = {q.opportunity_id for q in quotes if q.opportunity_id}

    contacts = {
        c.id: _contact_label(c)
        for c in (await session.scalars(select(Contact).where(Contact.id.in_(c_ids)))).all()
    }
    opps: dict[uuid.UUID, str] = {}
    if o_ids:
        opps = dict(
            (
                await session.execute(
                    select(SalesOpportunity.id, SalesOpportunity.title).where(
                        SalesOpportunity.id.in_(o_ids)
                    )
                )
            ).all()
        )
    orders_by_quote = dict(
        (
            await session.execute(
                select(SalesOrder.quote_id, SalesOrder.id).where(SalesOrder.quote_id.in_(q_ids))
            )
        ).all()
    )

    return [
        QuoteView(
            id=q.id,
            quote_number=q.quote_number,
            contact_id=q.contact_id,
            contact_name=contacts.get(q.contact_id, "Cliente"),
            opportunity_id=q.opportunity_id,
            opportunity_title=opps.get(q.opportunity_id) if q.opportunity_id else None,
            conversation_id=q.conversation_id,
            title=q.title,
            status=q.status,  # type: ignore[arg-type]
            version=q.version,
            currency=q.currency.strip(),
            subtotal=q.subtotal,
            discount_amount=q.discount_amount,
            tax_rate=q.tax_rate,
            tax_amount=q.tax_amount,
            total=q.total,
            valid_until=q.valid_until,
            notes=q.notes,
            requires_human_approval=q.requires_human_approval,
            approved_by=q.approved_by,
            approved_at=q.approved_at,
            sent_by=q.sent_by,
            sent_at=q.sent_at,
            source=q.source,  # type: ignore[arg-type]
            order_id=orders_by_quote.get(q.id),
            created_at=q.created_at,
            updated_at=q.updated_at,
        )
        for q in quotes
    ]


async def list_quotes(
    session: AsyncSession,
    *,
    status: QuoteStatus | None = None,
    contact_id: uuid.UUID | None = None,
    opportunity_id: uuid.UUID | None = None,
    conversation_id: uuid.UUID | None = None,
    limit: int = 100,
) -> list[QuoteView]:
    stmt = select(Quote)
    if status is not None:
        stmt = stmt.where(Quote.status == status)
    if contact_id is not None:
        stmt = stmt.where(Quote.contact_id == contact_id)
    if opportunity_id is not None:
        stmt = stmt.where(Quote.opportunity_id == opportunity_id)
    if conversation_id is not None:
        stmt = stmt.where(Quote.conversation_id == conversation_id)
    rows = list((await session.scalars(stmt.order_by(Quote.created_at.desc()).limit(limit))).all())
    return await _serialize_quotes(session, rows)


async def get_quote_detail(session: AsyncSession, quote_id: uuid.UUID) -> QuoteDetailView:
    q = await session.get(Quote, quote_id)
    if q is None:
        raise NotFoundError("No encontramos esa cotización")
    base = (await _serialize_quotes(session, [q]))[0]
    items = list(
        (
            await session.scalars(
                select(QuoteItem)
                .where(QuoteItem.quote_id == q.id)
                .order_by(QuoteItem.position.asc())
            )
        ).all()
    )
    versions = list(
        (
            await session.scalars(
                select(QuoteVersion)
                .where(QuoteVersion.quote_id == q.id)
                .order_by(QuoteVersion.version.desc())
            )
        ).all()
    )
    tenant = await session.get(Tenant, q.tenant_id)
    contact = await session.get(Contact, q.contact_id)
    return QuoteDetailView(
        **base.model_dump(),
        items=[
            QuoteItemView(
                id=i.id,
                catalog_item_id=i.catalog_item_id,
                position=i.position,
                name=i.name,
                description=i.description,
                quantity=i.quantity,
                unit_price=i.unit_price,
                discount_amount=i.discount_amount,
                line_total=i.line_total,
            )
            for i in items
        ],
        versions=[
            QuoteVersionView(
                id=v.id,
                version=v.version,
                snapshot=dict(v.snapshot or {}),
                created_by=v.created_by,
                created_at=v.created_at,
            )
            for v in versions
        ],
        tenant_name=tenant.name if tenant else "Negocio",
        contact_phone=(contact.crm_phone or contact.phone_e164) if contact else None,
        contact_email=contact.email if contact else None,
    )


async def create_quote(
    session: AsyncSession, member: Member, body: QuoteCreateInput
) -> QuoteDetailView:
    if await session.get(Contact, body.contact_id) is None:
        raise NotFoundError("No encontramos ese cliente en este negocio")
    if (
        body.opportunity_id is not None
        and await session.get(SalesOpportunity, body.opportunity_id) is None
    ):
        raise NotFoundError("No encontramos esa oportunidad en este negocio")
    if (
        body.conversation_id is not None
        and await session.get(Conversation, body.conversation_id) is None
    ):
        raise NotFoundError("No encontramos esa conversación en este negocio")

    resolved_items, subtotal = await _resolve_items(session, body.items)
    disc, tax, total = _compute_totals(subtotal, body.discount_amount, body.tax_rate)
    code = await _next_code(session, Quote, "COT")

    quote = Quote(
        tenant_id=member.tenant_id,
        quote_number=code,
        contact_id=body.contact_id,
        opportunity_id=body.opportunity_id,
        conversation_id=body.conversation_id,
        title=body.title,
        status="draft",
        version=1,
        currency=body.currency,
        subtotal=subtotal,
        discount_amount=disc,
        tax_rate=body.tax_rate,
        tax_amount=tax,
        total=total,
        valid_until=body.valid_until,
        notes=body.notes,
        requires_human_approval=body.requires_human_approval,
        source="panel",
        created_by=member.user_id,
        updated_by=member.user_id,
    )
    session.add(quote)
    await session.flush()

    for item in resolved_items:
        session.add(QuoteItem(tenant_id=member.tenant_id, quote_id=quote.id, **item))
    session.add(
        QuoteVersion(
            tenant_id=member.tenant_id,
            quote_id=quote.id,
            version=1,
            snapshot=_snapshot_payload(quote, resolved_items),
            created_by=member.user_id,
        )
    )
    await session.flush()
    await session.refresh(quote)

    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="quote.created",
        entity_type="quote",
        entity_id=quote.id,
        diff={"quote_number": quote.quote_number, "total": str(quote.total)},
    )
    return await get_quote_detail(session, quote.id)


async def create_automated_draft_quote(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    contact_id: uuid.UUID,
    title: str,
    catalog_items: list[tuple[uuid.UUID, Decimal]],
    opportunity_id: uuid.UUID | None = None,
    conversation_id: uuid.UUID | None = None,
    idempotency_key: str | None = None,
) -> Quote:
    """Borrador de cotización preparado por el agente usando solo ítems comprobados del catálogo.

    Nunca inventa precios, impuestos ni descuentos, y siempre exige aprobación humana.
    """
    if idempotency_key:
        existing = await session.scalar(
            select(Quote).where(Quote.idempotency_key == idempotency_key)
        )
        if existing is not None:
            return existing

    raw_items = [
        QuoteItemInput(catalog_item_id=cid, quantity=qty) for cid, qty in catalog_items
    ]
    resolved_items, subtotal = await _resolve_items(
        session, raw_items, strict_catalog_only=True
    )
    code = await _next_code(session, Quote, "COT")
    quote = Quote(
        tenant_id=tenant_id,
        quote_number=code,
        contact_id=contact_id,
        opportunity_id=opportunity_id,
        conversation_id=conversation_id,
        title=title.strip()[:140],
        status="draft",
        version=1,
        currency="USD",
        subtotal=subtotal,
        discount_amount=Decimal("0.00"),
        tax_rate=Decimal("0.00"),
        tax_amount=Decimal("0.00"),
        total=subtotal,
        requires_human_approval=True,
        source="agent",
        idempotency_key=idempotency_key,
    )
    session.add(quote)
    await session.flush()
    for item in resolved_items:
        session.add(QuoteItem(tenant_id=tenant_id, quote_id=quote.id, **item))
    session.add(
        QuoteVersion(
            tenant_id=tenant_id,
            quote_id=quote.id,
            version=1,
            snapshot=_snapshot_payload(quote, resolved_items),
            created_by=None,
        )
    )
    await session.flush()
    await session.refresh(quote)
    audit.record(
        session,
        tenant_id=tenant_id,
        actor_user_id=None,
        action="quote.agent_draft_created",
        entity_type="quote",
        entity_id=quote.id,
        diff={"quote_number": quote.quote_number, "total": str(quote.total)},
    )
    return quote


async def update_quote(
    session: AsyncSession, member: Member, quote_id: uuid.UUID, body: QuoteUpdateInput
) -> QuoteDetailView:
    quote = await session.get(Quote, quote_id, with_for_update=True)
    if quote is None:
        raise NotFoundError("No encontramos esa cotización")
    if quote.status not in ("draft", "sent"):
        raise ConflictError("Solo se pueden editar cotizaciones en borrador o enviadas")

    changes = body.model_dump(exclude_unset=True)
    if "title" in changes and changes["title"] is not None:
        quote.title = changes["title"]
    if "currency" in changes and changes["currency"] is not None:
        quote.currency = changes["currency"]
    if "valid_until" in changes:
        quote.valid_until = changes["valid_until"]
    if "notes" in changes:
        quote.notes = changes["notes"]
    if "requires_human_approval" in changes and changes["requires_human_approval"] is not None:
        quote.requires_human_approval = changes["requires_human_approval"]

    if body.items is not None:
        resolved_items, subtotal = await _resolve_items(session, body.items)
        await session.execute(delete(QuoteItem).where(QuoteItem.quote_id == quote.id))
        for item in resolved_items:
            session.add(QuoteItem(tenant_id=member.tenant_id, quote_id=quote.id, **item))
        quote.subtotal = subtotal
    else:
        existing_items = list(
            (
                await session.scalars(
                    select(QuoteItem)
                    .where(QuoteItem.quote_id == quote.id)
                    .order_by(QuoteItem.position.asc())
                )
            ).all()
        )
        resolved_items = [
            {
                "catalog_item_id": i.catalog_item_id,
                "position": i.position,
                "name": i.name,
                "description": i.description,
                "quantity": i.quantity,
                "unit_price": i.unit_price,
                "discount_amount": i.discount_amount,
                "line_total": i.line_total,
            }
            for i in existing_items
        ]

    next_disc = (
        body.discount_amount if body.discount_amount is not None else quote.discount_amount
    )
    next_tax_rate = body.tax_rate if body.tax_rate is not None else quote.tax_rate
    disc, tax, total = _compute_totals(quote.subtotal, next_disc, next_tax_rate)
    quote.discount_amount = disc
    quote.tax_rate = next_tax_rate
    quote.tax_amount = tax
    quote.total = total
    quote.version += 1
    quote.updated_by = member.user_id

    # Al editar, si requería aprobación previa, solicita nueva revisión antes de emitir.
    if quote.requires_human_approval and quote.status == "draft":
        quote.approved_by = None
        quote.approved_at = None

    session.add(
        QuoteVersion(
            tenant_id=member.tenant_id,
            quote_id=quote.id,
            version=quote.version,
            snapshot=_snapshot_payload(quote, resolved_items),
            created_by=member.user_id,
        )
    )
    await session.flush()
    await session.refresh(quote)

    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="quote.updated",
        entity_type="quote",
        entity_id=quote.id,
        diff={"version": quote.version, "total": str(quote.total)},
    )
    return await get_quote_detail(session, quote.id)


async def approve_quote(
    session: AsyncSession, member: Member, quote_id: uuid.UUID
) -> QuoteDetailView:
    quote = await session.get(Quote, quote_id, with_for_update=True)
    if quote is None:
        raise NotFoundError("No encontramos esa cotización")
    if quote.status != "draft":
        raise ConflictError("Solo se pueden aprobar cotizaciones en borrador")
    quote.approved_by = member.user_id
    quote.approved_at = datetime.now(UTC)
    quote.updated_by = member.user_id
    await session.flush()
    await session.refresh(quote)
    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="quote.approved",
        entity_type="quote",
        entity_id=quote.id,
        diff={"version": quote.version},
    )
    return await get_quote_detail(session, quote.id)


async def change_quote_status(
    session: AsyncSession, member: Member, quote_id: uuid.UUID, body: QuoteStatusInput
) -> QuoteDetailView:
    quote = await session.get(Quote, quote_id, with_for_update=True)
    if quote is None:
        raise NotFoundError("No encontramos esa cotización")
    target = body.status
    if quote.status == target:
        return await get_quote_detail(session, quote.id)

    now = datetime.now(UTC)
    if target == "sent":
        if quote.status != "draft":
            raise ConflictError("Solo se pueden emitir cotizaciones en borrador")
        if quote.requires_human_approval and quote.approved_at is None:
            raise ConflictError(
                "Esta cotización requiere aprobación humana antes de emitirse o enviarse."
            )
        quote.sent_by = member.user_id
        quote.sent_at = now
    elif target == "accepted":
        if quote.status not in ("draft", "sent"):
            raise ConflictError("Solo se pueden aceptar cotizaciones en borrador o enviadas")
        if quote.valid_until is not None and quote.valid_until < now.date():
            raise ConflictError("La cotización está vencida; actualiza su vigencia para aceptarla")

    prev = quote.status
    quote.status = target
    quote.updated_by = member.user_id
    await session.flush()
    await session.refresh(quote)
    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="quote.status_changed",
        entity_type="quote",
        entity_id=quote.id,
        diff={"from": prev, "to": target},
    )
    return await get_quote_detail(session, quote.id)


# ---------------------------------------------------------------------------
# Pedidos operativos derivados de cotizaciones aceptadas
# ---------------------------------------------------------------------------


async def _serialize_orders(session: AsyncSession, orders: list[SalesOrder]) -> list[OrderView]:
    if not orders:
        return []
    c_ids = {o.contact_id for o in orders}
    q_ids = {o.quote_id for o in orders if o.quote_id}
    opp_ids = {o.opportunity_id for o in orders if o.opportunity_id}

    contacts = {
        c.id: _contact_label(c)
        for c in (await session.scalars(select(Contact).where(Contact.id.in_(c_ids)))).all()
    }
    quotes_map: dict[uuid.UUID, str] = {}
    if q_ids:
        quotes_map = dict(
            (
                await session.execute(
                    select(Quote.id, Quote.quote_number).where(Quote.id.in_(q_ids))
                )
            ).all()
        )
    opps_map: dict[uuid.UUID, str] = {}
    if opp_ids:
        opps_map = dict(
            (
                await session.execute(
                    select(SalesOpportunity.id, SalesOpportunity.title).where(
                        SalesOpportunity.id.in_(opp_ids)
                    )
                )
            ).all()
        )

    return [
        OrderView(
            id=o.id,
            order_number=o.order_number,
            quote_id=o.quote_id,
            quote_number=quotes_map.get(o.quote_id) if o.quote_id else None,
            contact_id=o.contact_id,
            contact_name=contacts.get(o.contact_id, "Cliente"),
            opportunity_id=o.opportunity_id,
            opportunity_title=opps_map.get(o.opportunity_id) if o.opportunity_id else None,
            conversation_id=o.conversation_id,
            status=o.status,  # type: ignore[arg-type]
            currency=o.currency.strip(),
            subtotal=o.subtotal,
            discount_amount=o.discount_amount,
            tax_amount=o.tax_amount,
            total=o.total,
            items_snapshot=list(o.items_snapshot or []),
            operational_notes=o.operational_notes,
            payment_confirmed=o.payment_confirmed,
            created_at=o.created_at,
            updated_at=o.updated_at,
        )
        for o in orders
    ]


async def convert_quote_to_order(
    session: AsyncSession,
    member: Member,
    quote_id: uuid.UUID,
    body: OrderFromQuoteInput | None = None,
) -> OrderView:
    quote = await session.get(Quote, quote_id, with_for_update=True)
    if quote is None:
        raise NotFoundError("No encontramos esa cotización")
    if quote.status != "accepted":
        raise ConflictError("Solo se puede generar un pedido desde una cotización aceptada")

    items = list(
        (
            await session.scalars(
                select(QuoteItem)
                .where(QuoteItem.quote_id == quote.id)
                .order_by(QuoteItem.position.asc())
            )
        ).all()
    )
    code = await _next_code(session, SalesOrder, "PED")
    order = SalesOrder(
        tenant_id=member.tenant_id,
        order_number=code,
        quote_id=quote.id,
        contact_id=quote.contact_id,
        opportunity_id=quote.opportunity_id,
        conversation_id=quote.conversation_id,
        status="pending",
        currency=quote.currency,
        subtotal=quote.subtotal,
        discount_amount=quote.discount_amount,
        tax_amount=quote.tax_amount,
        total=quote.total,
        items_snapshot=[
            {
                "catalog_item_id": str(i.catalog_item_id) if i.catalog_item_id else None,
                "name": i.name,
                "quantity": str(i.quantity),
                "unit_price": str(i.unit_price),
                "discount_amount": str(i.discount_amount),
                "line_total": str(i.line_total),
            }
            for i in items
        ],
        operational_notes=body.operational_notes if body else None,
        payment_confirmed=False,  # Nunca afirma pago sin confirmación de pasarela autorizada.
        created_by=member.user_id,
        updated_by=member.user_id,
    )
    session.add(order)
    try:
        await session.flush()
    except IntegrityError as exc:
        raise ConflictError("Esta cotización ya fue convertida en un pedido") from exc
    await session.refresh(order)

    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="order.created_from_quote",
        entity_type="sales_order",
        entity_id=order.id,
        diff={"order_number": order.order_number, "quote_id": str(quote.id)},
    )
    return (await _serialize_orders(session, [order]))[0]


async def list_orders(
    session: AsyncSession,
    *,
    status: OrderStatus | None = None,
    contact_id: uuid.UUID | None = None,
    opportunity_id: uuid.UUID | None = None,
    limit: int = 100,
) -> list[OrderView]:
    stmt = select(SalesOrder)
    if status is not None:
        stmt = stmt.where(SalesOrder.status == status)
    if contact_id is not None:
        stmt = stmt.where(SalesOrder.contact_id == contact_id)
    if opportunity_id is not None:
        stmt = stmt.where(SalesOrder.opportunity_id == opportunity_id)
    rows = list(
        (await session.scalars(stmt.order_by(SalesOrder.created_at.desc()).limit(limit))).all()
    )
    return await _serialize_orders(session, rows)


async def update_order(
    session: AsyncSession, member: Member, order_id: uuid.UUID, body: OrderUpdateInput
) -> OrderView:
    order = await session.get(SalesOrder, order_id, with_for_update=True)
    if order is None:
        raise NotFoundError("No encontramos ese pedido")
    changes = body.model_dump(exclude_unset=True)
    prev_status = order.status
    if "status" in changes and changes["status"] is not None:
        order.status = changes["status"]
    if "operational_notes" in changes:
        order.operational_notes = changes["operational_notes"]
    order.updated_by = member.user_id
    await session.flush()
    await session.refresh(order)
    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="order.updated",
        entity_type="sales_order",
        entity_id=order.id,
        diff={"from_status": prev_status, "to_status": order.status},
    )
    return (await _serialize_orders(session, [order]))[0]
