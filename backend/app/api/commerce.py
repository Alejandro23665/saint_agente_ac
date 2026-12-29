"""API de cotizaciones versionadas y pedidos operativos (/quotes y /orders)."""

import uuid
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import Factory, current_member
from app.db.session import tenant_session
from app.services import commerce, members
from app.services.members import Member

router = APIRouter(tags=["cotizaciones_y_pedidos"])
CurrentMember = Annotated[Member, Depends(current_member)]
Limit = Annotated[int, Query(ge=1, le=200)]


async def commerce_session(
    member: CurrentMember, factory: Factory
) -> AsyncIterator[AsyncSession]:
    try:
        async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
            yield session
    except members.NotFoundError as exc:
        raise HTTPException(404, str(exc) or "No encontramos esa cotización o pedido") from exc
    except members.PermissionDeniedError as exc:
        raise HTTPException(403, str(exc)) from exc
    except members.ConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except members.InvalidInputError as exc:
        raise HTTPException(422, str(exc)) from exc


Session = Annotated[AsyncSession, Depends(commerce_session, scope="function")]


@router.get("/quotes", response_model=list[commerce.QuoteView])
async def list_quotes(
    db: Session,
    status: commerce.QuoteStatus | None = None,
    contact_id: uuid.UUID | None = None,
    opportunity_id: uuid.UUID | None = None,
    conversation_id: uuid.UUID | None = None,
    limit: Limit = 100,
):
    return await commerce.list_quotes(
        db,
        status=status,
        contact_id=contact_id,
        opportunity_id=opportunity_id,
        conversation_id=conversation_id,
        limit=limit,
    )


@router.post("/quotes", status_code=201, response_model=commerce.QuoteDetailView)
async def create_quote(
    body: commerce.QuoteCreateInput, member: CurrentMember, db: Session
):
    return await commerce.create_quote(db, member, body)


@router.get("/quotes/{quote_id}", response_model=commerce.QuoteDetailView)
async def get_quote(quote_id: uuid.UUID, db: Session):
    return await commerce.get_quote_detail(db, quote_id)


@router.patch("/quotes/{quote_id}", response_model=commerce.QuoteDetailView)
async def update_quote(
    quote_id: uuid.UUID,
    body: commerce.QuoteUpdateInput,
    member: CurrentMember,
    db: Session,
):
    return await commerce.update_quote(db, member, quote_id, body)


@router.post("/quotes/{quote_id}/approve", response_model=commerce.QuoteDetailView)
async def approve_quote(quote_id: uuid.UUID, member: CurrentMember, db: Session):
    return await commerce.approve_quote(db, member, quote_id)


@router.post("/quotes/{quote_id}/status", response_model=commerce.QuoteDetailView)
async def change_quote_status(
    quote_id: uuid.UUID,
    body: commerce.QuoteStatusInput,
    member: CurrentMember,
    db: Session,
):
    return await commerce.change_quote_status(db, member, quote_id, body)


@router.post("/quotes/{quote_id}/order", status_code=201, response_model=commerce.OrderView)
async def convert_quote_to_order(
    quote_id: uuid.UUID,
    member: CurrentMember,
    db: Session,
    body: commerce.OrderFromQuoteInput | None = None,
):
    return await commerce.convert_quote_to_order(db, member, quote_id, body)


@router.get("/orders", response_model=list[commerce.OrderView])
async def list_orders(
    db: Session,
    status: commerce.OrderStatus | None = None,
    contact_id: uuid.UUID | None = None,
    opportunity_id: uuid.UUID | None = None,
    limit: Limit = 100,
):
    return await commerce.list_orders(
        db,
        status=status,
        contact_id=contact_id,
        opportunity_id=opportunity_id,
        limit=limit,
    )


@router.patch("/orders/{order_id}", response_model=commerce.OrderView)
async def update_order(
    order_id: uuid.UUID,
    body: commerce.OrderUpdateInput,
    member: CurrentMember,
    db: Session,
):
    return await commerce.update_order(db, member, order_id, body)
