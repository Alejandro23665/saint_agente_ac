"""Catálogo de productos y servicios del negocio."""

import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.session import SessionFactory, tenant_session
from app.models import CatalogItem
from app.models.enums import CatalogItemType
from app.services.agents import resolve_profile
from app.services.members import (
    ConflictError,
    InvalidInputError,
    Member,
    NotFoundError,
    PermissionDeniedError,
    can_edit_tenant,
)

Factory = async_sessionmaker[AsyncSession]
MAX_BULK_ITEMS = 100


def _require_manage(member: Member) -> None:
    if not can_edit_tenant(member.role):
        raise PermissionDeniedError("Tu rol no te permite editar el catálogo")


def _clean_currency(currency: str | None) -> str:
    clean = (currency or "USD").strip().upper()[:3]
    return clean or "USD"


def _clean_optional(value: str | None) -> str | None:
    if value is None:
        return None
    clean = value.strip()
    return clean or None


def _validate_numbers(price: Decimal | None, stock: int | None) -> None:
    if price is not None and price < 0:
        raise InvalidInputError("El precio no puede ser negativo")
    if stock is not None and stock < 0:
        raise InvalidInputError("El stock no puede ser negativo")


def _attrs_with_category(current: dict[str, Any] | None, category: str | None) -> dict[str, Any]:
    attrs = dict(current or {})
    clean = _clean_optional(category)
    if clean is not None:
        attrs["category"] = clean
    else:
        attrs.pop("category", None)
    return attrs


async def list_items(
    member: Member,
    *,
    factory: Factory = SessionFactory,
) -> list[CatalogItem]:
    async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
        agent = await resolve_profile(session, member.tenant_id, member.agent_id)
        rows = await session.scalars(
            select(CatalogItem)
            .where(CatalogItem.agent_id == agent.id)
            .order_by(CatalogItem.is_active.desc(), CatalogItem.name.asc())
        )
        return list(rows)


async def create_item(
    member: Member,
    *,
    name: str,
    description: str | None = None,
    item_type: CatalogItemType = CatalogItemType.PRODUCT,
    price: Decimal | None = None,
    currency: str = "USD",
    stock: int | None = None,
    sku: str | None = None,
    category: str | None = None,
    is_active: bool = True,
    factory: Factory = SessionFactory,
) -> CatalogItem:
    _require_manage(member)
    clean_name = name.strip()
    if not clean_name:
        raise InvalidInputError("El nombre del producto es obligatorio")
    _validate_numbers(price, stock)
    attrs = _attrs_with_category(None, category)

    async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
        agent = await resolve_profile(session, member.tenant_id, member.agent_id)
        item = CatalogItem(
            tenant_id=member.tenant_id,
            agent_id=agent.id,
            sku=_clean_optional(sku),
            name=clean_name,
            description=_clean_optional(description),
            item_type=item_type,
            price=price,
            currency=_clean_currency(currency),
            stock=stock,
            attributes=attrs,
            is_active=is_active,
        )
        session.add(item)
        try:
            await session.flush()
        except IntegrityError as exc:
            raise ConflictError("Ya existe un producto con ese SKU") from exc
        await session.refresh(item)
        return item


async def bulk_create_items(
    member: Member,
    items_data: list[dict[str, Any]],
    *,
    factory: Factory = SessionFactory,
) -> list[CatalogItem]:
    _require_manage(member)
    if len(items_data) > MAX_BULK_ITEMS:
        raise InvalidInputError(f"Máximo {MAX_BULK_ITEMS} productos por carga")

    created: list[CatalogItem] = []
    async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
        agent = await resolve_profile(session, member.tenant_id, member.agent_id)
        for entry in items_data:
            raw_name = entry.get("name")
            clean_name = raw_name.strip() if isinstance(raw_name, str) else ""
            if not clean_name:
                continue
            price = entry.get("price")
            stock = entry.get("stock")
            _validate_numbers(price, stock)
            item_type = entry.get("item_type") or CatalogItemType.PRODUCT
            attrs = _attrs_with_category(None, entry.get("category"))
            item = CatalogItem(
                tenant_id=member.tenant_id,
                agent_id=agent.id,
                sku=_clean_optional(entry.get("sku")),
                name=clean_name,
                description=_clean_optional(entry.get("description")),
                item_type=item_type,
                price=price,
                currency=_clean_currency(entry.get("currency")),
                stock=stock,
                attributes=attrs,
                is_active=bool(entry.get("is_active", True)),
            )
            session.add(item)
            created.append(item)

        if created:
            try:
                await session.flush()
            except IntegrityError as exc:
                raise ConflictError("Ya existe un producto con uno de esos SKU") from exc
            for item in created:
                await session.refresh(item)
    return created


async def update_item(
    member: Member,
    item_id: uuid.UUID,
    *,
    fields: dict[str, Any],
    factory: Factory = SessionFactory,
) -> CatalogItem:
    _require_manage(member)
    async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
        agent = await resolve_profile(session, member.tenant_id, member.agent_id)
        item = await session.scalar(
            select(CatalogItem).where(CatalogItem.id == item_id, CatalogItem.agent_id == agent.id)
        )
        if item is None:
            raise NotFoundError("Ese producto no existe en este catálogo")

        if "name" in fields:
            raw_name = fields["name"]
            clean_name = raw_name.strip() if isinstance(raw_name, str) else ""
            if not clean_name:
                raise InvalidInputError("El nombre del producto es obligatorio")
            item.name = clean_name

        if "description" in fields:
            item.description = _clean_optional(fields["description"])
        if "item_type" in fields and fields["item_type"] is not None:
            item.item_type = fields["item_type"]

        next_price = fields.get("price", item.price)
        next_stock = fields.get("stock", item.stock)
        _validate_numbers(next_price, next_stock)

        if "price" in fields:
            item.price = fields["price"]
        if "stock" in fields:
            item.stock = fields["stock"]
        if "currency" in fields:
            item.currency = _clean_currency(fields["currency"])
        if "sku" in fields:
            item.sku = _clean_optional(fields["sku"])
        if "category" in fields:
            item.attributes = _attrs_with_category(item.attributes, fields["category"])
        if "is_active" in fields and fields["is_active"] is not None:
            item.is_active = bool(fields["is_active"])

        try:
            await session.flush()
        except IntegrityError as exc:
            raise ConflictError("Ya existe un producto con ese SKU") from exc
        await session.refresh(item)
        return item


async def delete_item(
    member: Member,
    item_id: uuid.UUID,
    *,
    factory: Factory = SessionFactory,
) -> None:
    _require_manage(member)
    async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
        agent = await resolve_profile(session, member.tenant_id, member.agent_id)
        item = await session.scalar(
            select(CatalogItem).where(CatalogItem.id == item_id, CatalogItem.agent_id == agent.id)
        )
        if item is None:
            raise NotFoundError("Ese producto no existe en este catálogo")
        await session.delete(item)


def render_catalog_context(items: list[CatalogItem]) -> str:
    """Formatea los productos y servicios del catálogo como contexto para el agente."""
    if not items:
        return ""
    lines: list[str] = []
    for item in items:
        cat = (item.attributes or {}).get("category")
        title = f"{item.name} [{cat}]" if cat else item.name
        price_str = (
            f"{item.price} {item.currency.strip()}"
            if item.price is not None
            else "Precio por consultar"
        )
        if not item.is_active or item.stock == 0:
            avail = "Agotado"
        elif item.stock is not None:
            avail = f"Stock: {item.stock}"
        else:
            avail = "Disponible"

        parts = [title, price_str, avail]
        if item.description and item.description.strip():
            parts.append(item.description.strip())
        lines.append("- " + " | ".join(parts))

    body = "\n".join(lines)
    return f"Catálogo del negocio (datos de referencia):\n<catalogo>\n{body}\n</catalogo>"
