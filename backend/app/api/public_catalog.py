"""Catálogo web público de solo lectura por slug de negocio: GET /public/catalog/{slug}.

Seguridad y aislamiento:
- Expone únicamente negocios activos (`is_active = True`, `deleted_at IS NULL`) y
  productos/servicios activos (`is_active = True`) de ese negocio específico.
- Usa `tenant_session(tenant.id)` tras resolver el `slug`, manteniendo RLS forzado.
- Nunca expone contactos, conversaciones, usuarios, credenciales ni métricas internas.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, text

from app.api.auth import Factory
from app.db.session import tenant_session
from app.models import CatalogItem, Tenant
from app.services.agents import ensure_active_agent

router = APIRouter(prefix="/public", tags=["publico"])


class PublicCatalogItem(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    item_type: str
    price: float | None
    currency: str
    category: str | None
    in_stock: bool


class PublicCatalogOut(BaseModel):
    slug: str
    business_name: str
    business_type: str | None
    description: str | None
    business_phone: str | None
    timezone: str
    payment_methods: list[str]
    delivery_methods: list[str]
    categories: list[str]
    items: list[PublicCatalogItem]


def _str_list(raw: object) -> list[str]:
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for item in raw:
        if isinstance(item, str) and item.strip():
            out.append(item.strip())
        elif isinstance(item, dict):
            label = item.get("name") or item.get("label") or item.get("method")
            if isinstance(label, str) and label.strip():
                out.append(label.strip())
    return out


@router.get("/catalog/{slug}", response_model=PublicCatalogOut)
async def get_public_catalog(slug: str, factory: Factory) -> PublicCatalogOut:
    clean_slug = slug.strip().lower()
    if not clean_slug or len(clean_slug) > 100:
        raise HTTPException(404, "Catálogo no encontrado")

    async with factory() as lookup_db, lookup_db.begin():
        tenant_id = (
            await lookup_db.execute(
                text(
                    "SELECT id FROM admin_list_tenants() "
                    "WHERE lower(slug) = :slug AND is_active = true LIMIT 1"
                ),
                {"slug": clean_slug},
            )
        ).scalar_one_or_none()

    if tenant_id is None:
        raise HTTPException(404, "Catálogo no encontrado")

    async with tenant_session(tenant_id, factory=factory) as db:
        tenant = (
            await db.execute(
                select(Tenant).where(
                    Tenant.id == tenant_id,
                    Tenant.is_active.is_(True),
                    Tenant.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if tenant is None:
            raise HTTPException(404, "Catálogo no encontrado")
        agent = await ensure_active_agent(db, tenant_id)
        rows = (
            (
                await db.execute(
                    select(CatalogItem)
                    .where(CatalogItem.agent_id == agent.id, CatalogItem.is_active.is_(True))
                    .order_by(CatalogItem.name)
                )
            )
            .scalars()
            .all()
        )

    items: list[PublicCatalogItem] = []
    categories_set: set[str] = set()
    for row in rows:
        attrs = row.attributes or {}
        raw_cat = attrs.get("category")
        category = str(raw_cat).strip() if raw_cat else None
        if category:
            categories_set.add(category)
        items.append(
            PublicCatalogItem(
                id=row.id,
                name=row.name,
                description=row.description,
                item_type=row.item_type.value,
                price=float(row.price) if row.price is not None else None,
                currency=row.currency.strip(),
                category=category,
                in_stock=row.stock is None or row.stock > 0,
            )
        )

    return PublicCatalogOut(
        slug=tenant.slug,
        business_name=tenant.name,
        business_type=tenant.business_type,
        description=tenant.description,
        business_phone=tenant.business_phone,
        timezone=tenant.timezone,
        payment_methods=_str_list(tenant.payment_methods),
        delivery_methods=_str_list(tenant.delivery_methods),
        categories=sorted(categories_set),
        items=items,
    )
