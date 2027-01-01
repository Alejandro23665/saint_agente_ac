"""Rutas del catálogo de productos y servicios: /catalog/..."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field

from app.api.agent_scope import scoped_member
from app.api.auth import Factory
from app.models import CatalogItem
from app.models.enums import CatalogItemType
from app.services import catalog, members
from app.services.members import Member

router = APIRouter(prefix="/catalog", tags=["catalog"])

CurrentMember = Annotated[Member, Depends(scoped_member)]

ERRORS = (
    members.PermissionDeniedError,
    members.ConflictError,
    members.InvalidInputError,
    members.NotFoundError,
)


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, members.PermissionDeniedError):
        return HTTPException(status.HTTP_403_FORBIDDEN, str(exc))
    if isinstance(exc, members.ConflictError):
        return HTTPException(status.HTTP_409_CONFLICT, str(exc))
    if isinstance(exc, members.InvalidInputError):
        return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc))
    return HTTPException(status.HTTP_404_NOT_FOUND, str(exc))


class CatalogItemOut(BaseModel):
    id: uuid.UUID
    sku: str | None
    name: str
    description: str | None
    item_type: CatalogItemType
    price: float | None
    currency: str
    stock: int | None
    category: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class CatalogItemIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    item_type: CatalogItemType = CatalogItemType.PRODUCT
    price: Decimal | None = None
    currency: str = Field(default="USD", max_length=10)
    stock: int | None = None
    sku: str | None = Field(default=None, max_length=100)
    category: str | None = Field(default=None, max_length=100)
    is_active: bool = True


class CatalogBulkIn(BaseModel):
    items: list[CatalogItemIn] = Field(min_length=1, max_length=100)


class CatalogItemPatch(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    item_type: CatalogItemType | None = None
    price: Decimal | None = None
    currency: str | None = Field(default=None, max_length=10)
    stock: int | None = None
    sku: str | None = Field(default=None, max_length=100)
    category: str | None = Field(default=None, max_length=100)
    is_active: bool | None = None


def _to_out(item: CatalogItem) -> CatalogItemOut:
    attrs = item.attributes or {}
    raw_cat = attrs.get("category")
    category = str(raw_cat).strip() if raw_cat else None
    return CatalogItemOut(
        id=item.id,
        sku=item.sku,
        name=item.name,
        description=item.description,
        item_type=item.item_type,
        price=float(item.price) if item.price is not None else None,
        currency=item.currency.strip(),
        stock=item.stock,
        category=category or None,
        is_active=item.is_active,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


@router.get("", response_model=list[CatalogItemOut])
async def list_catalog(member: CurrentMember, factory: Factory) -> list[CatalogItemOut]:
    items = await catalog.list_items(member, factory=factory)
    return [_to_out(item) for item in items]


@router.post("", response_model=CatalogItemOut, status_code=status.HTTP_201_CREATED)
async def create_catalog_item(
    body: CatalogItemIn,
    member: CurrentMember,
    factory: Factory,
) -> CatalogItemOut:
    try:
        item = await catalog.create_item(
            member,
            name=body.name,
            description=body.description,
            item_type=body.item_type,
            price=body.price,
            currency=body.currency,
            stock=body.stock,
            sku=body.sku,
            category=body.category,
            is_active=body.is_active,
            factory=factory,
        )
    except ERRORS as exc:
        raise _http_error(exc) from exc
    return _to_out(item)


@router.post("/bulk", response_model=list[CatalogItemOut], status_code=status.HTTP_201_CREATED)
async def bulk_create_catalog_items(
    body: CatalogBulkIn,
    member: CurrentMember,
    factory: Factory,
) -> list[CatalogItemOut]:
    try:
        items = await catalog.bulk_create_items(
            member,
            [entry.model_dump() for entry in body.items],
            factory=factory,
        )
    except ERRORS as exc:
        raise _http_error(exc) from exc
    return [_to_out(item) for item in items]


@router.patch("/{item_id}", response_model=CatalogItemOut)
async def update_catalog_item(
    item_id: uuid.UUID,
    body: CatalogItemPatch,
    member: CurrentMember,
    factory: Factory,
) -> CatalogItemOut:
    try:
        item = await catalog.update_item(
            member,
            item_id,
            fields=body.model_dump(exclude_unset=True),
            factory=factory,
        )
    except ERRORS as exc:
        raise _http_error(exc) from exc
    return _to_out(item)


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_catalog_item(
    item_id: uuid.UUID,
    member: CurrentMember,
    factory: Factory,
) -> Response:
    try:
        await catalog.delete_item(member, item_id, factory=factory)
    except ERRORS as exc:
        raise _http_error(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
