"""API de clientes dentro del negocio activo."""

import uuid
from collections.abc import AsyncIterator
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import Factory, current_member
from app.db.session import tenant_session
from app.models import Conversation, CRMActivity, CRMField, CRMTag
from app.services import audit, crm, members
from app.services.members import Member

router = APIRouter(prefix="/customers", tags=["clientes"])
CurrentMember = Annotated[Member, Depends(current_member)]
Limit = Annotated[int, Query(ge=1, le=100)]


async def crm_session(member: CurrentMember, factory: Factory) -> AsyncIterator[AsyncSession]:
    try:
        async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
            yield session
    except members.NotFoundError as exc:
        raise HTTPException(404, "No encontramos esa ficha o actividad") from exc
    except members.PermissionDeniedError as exc:
        raise HTTPException(403, str(exc)) from exc
    except members.ConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except members.InvalidInputError as exc:
        raise HTTPException(422, str(exc)) from exc


Session = Annotated[AsyncSession, Depends(crm_session, scope="function")]


class CustomerPage(BaseModel):
    items: list[crm.CustomerCard]
    after: uuid.UUID | None


class HistoryPage(BaseModel):
    items: list[crm.HistoryView]
    after: uuid.UUID | None


class ActivityPage(BaseModel):
    items: list[crm.ActivityView]
    after: uuid.UUID | None


@router.get("")
async def list_customers(
    db: Session,
    q: Annotated[crm.SafeText, Query(max_length=100)] = "",
    status: crm.SalesStatus | None = None,
    origin: Literal["manual", "whatsapp", "instagram"] | None = None,
    owner: uuid.UUID | None = None,
    tag: uuid.UUID | None = None,
    after: uuid.UUID | None = None,
    limit: Limit = 30,
) -> CustomerPage:
    items, cursor = await crm.customers(
        db,
        q=q,
        status=status,
        origin=origin,
        owner=owner,
        tag=tag,
        after=after,
        limit=limit,
    )
    return CustomerPage(items=items, after=cursor)


@router.post("", status_code=201)
async def create_customer(
    body: crm.CustomerCreate,
    member: CurrentMember,
    db: Session,
) -> crm.Customer:
    return await crm.save_customer(db, member, body)


@router.get("/tags", response_model=list[crm.TagView])
async def tags(db: Session):
    return list(await db.scalars(select(CRMTag).order_by(CRMTag.name)))


@router.post("/tags", status_code=201, response_model=crm.TagView)
async def create_tag(body: crm.TagInput, member: CurrentMember, db: Session):
    crm.require_manager(member)
    row = await db.scalar(
        insert(CRMTag)
        .values(
            tenant_id=member.tenant_id,
            name=body.name,
        )
        .on_conflict_do_nothing()
        .returning(CRMTag)
    )
    if row is None:
        raise members.ConflictError("Ya hay una etiqueta con ese nombre")
    audit.record(
        db,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="crm.tag.create",
        entity_type="crm_tag",
        entity_id=row.id,
    )
    return row


@router.patch("/tags/{tag_id}", response_model=crm.TagView)
async def update_tag(
    tag_id: uuid.UUID,
    body: crm.TagInput,
    member: CurrentMember,
    db: Session,
):
    crm.require_manager(member)
    tag = await db.get(CRMTag, tag_id, with_for_update=True)
    if tag is None:
        raise members.NotFoundError
    tag.name = body.name
    try:
        await db.flush()
    except IntegrityError as exc:
        raise members.ConflictError("Ya hay una etiqueta con ese nombre") from exc
    audit.record(
        db,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="crm.tag.update",
        entity_type="crm_tag",
        entity_id=tag.id,
    )
    return tag


@router.delete("/tags/{tag_id}", status_code=204)
async def delete_tag(
    tag_id: uuid.UUID,
    member: CurrentMember,
    db: Session,
) -> None:
    crm.require_manager(member)
    tag = await db.get(CRMTag, tag_id, with_for_update=True)
    if tag is None:
        raise members.NotFoundError
    await db.delete(tag)
    await db.flush()
    audit.record(
        db,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="crm.tag.delete",
        entity_type="crm_tag",
        entity_id=tag_id,
    )


@router.get("/fields", response_model=list[crm.FieldView])
async def fields(db: Session):
    query = select(CRMField).order_by(CRMField.is_active.desc(), CRMField.name)
    return list(await db.scalars(query))


@router.post("/fields", status_code=201, response_model=crm.FieldView)
async def create_field(body: crm.FieldInput, member: CurrentMember, db: Session):
    crm.require_manager(member)
    row = await db.scalar(
        insert(CRMField)
        .values(
            tenant_id=member.tenant_id,
            name=body.name,
            kind=body.kind,
        )
        .on_conflict_do_nothing()
        .returning(CRMField)
    )
    if row is None:
        raise members.ConflictError("Ya hay un campo con ese nombre")
    audit.record(
        db,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="crm.field.create",
        entity_type="crm_field",
        entity_id=row.id,
    )
    return row


@router.patch("/fields/{field_id}", response_model=crm.FieldView)
async def update_field(
    field_id: uuid.UUID,
    body: crm.FieldUpdate,
    member: CurrentMember,
    db: Session,
):
    crm.require_manager(member)
    field = await db.get(CRMField, field_id, with_for_update=True)
    if field is None:
        raise members.NotFoundError
    field.name, field.is_active = body.name, body.is_active
    try:
        await db.flush()
    except IntegrityError as exc:
        raise members.ConflictError("Ya hay un campo con ese nombre") from exc
    audit.record(
        db,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="crm.field.update",
        entity_type="crm_field",
        entity_id=field.id,
        diff={"is_active": field.is_active},
    )
    return field


@router.get("/{contact_id}")
async def get_customer(contact_id: uuid.UUID, db: Session) -> crm.Customer:
    return await crm.customer_detail(db, await crm.find_contact(db, contact_id))


@router.patch("/{contact_id}")
async def update_customer(
    contact_id: uuid.UUID,
    body: crm.CustomerPatch,
    member: CurrentMember,
    db: Session,
) -> crm.Customer:
    return await crm.save_customer(db, member, body, contact_id)


@router.get("/{contact_id}/conversations")
async def history(
    contact_id: uuid.UUID,
    db: Session,
    after: uuid.UUID | None = None,
    limit: Limit = 30,
) -> HistoryPage:
    await crm.find_contact(db, contact_id)
    query = select(
        Conversation.id,
        Conversation.status,
        Conversation.last_message_at,
        Conversation.created_at,
    ).where(Conversation.contact_id == contact_id)
    if after:
        cursor = select(Conversation.created_at, Conversation.id).where(
            Conversation.contact_id == contact_id,
            Conversation.id == after,
        )
        query = query.where(
            tuple_(Conversation.created_at, Conversation.id) < cursor.scalar_subquery()
        )
    page = query.order_by(Conversation.created_at.desc(), Conversation.id.desc()).limit(limit + 1)
    rows = (await db.execute(page)).mappings().all()
    return HistoryPage(
        items=[crm.HistoryView(**row) for row in rows[:limit]],
        after=rows[limit - 1]["id"] if len(rows) > limit else None,
    )


@router.get("/{contact_id}/activities")
async def activities(
    contact_id: uuid.UUID,
    db: Session,
    kind: crm.ActivityKind | None = None,
    pending: bool = False,
    after: uuid.UUID | None = None,
    limit: Limit = 30,
) -> ActivityPage:
    await crm.find_contact(db, contact_id)
    query = select(CRMActivity).where(CRMActivity.contact_id == contact_id)
    if kind:
        query = query.where(CRMActivity.kind == kind)
    if pending:
        query = query.where(CRMActivity.kind == "task", CRMActivity.completed_at.is_(None))
    if after:
        cursor = select(CRMActivity.created_at, CRMActivity.id).where(
            CRMActivity.contact_id == contact_id,
            CRMActivity.id == after,
        )
        query = query.where(
            tuple_(CRMActivity.created_at, CRMActivity.id) < cursor.scalar_subquery()
        )
    page = query.order_by(CRMActivity.created_at.desc(), CRMActivity.id.desc()).limit(limit + 1)
    rows = list(await db.scalars(page))
    return ActivityPage(
        items=[crm.ActivityView.model_validate(row) for row in rows[:limit]],
        after=rows[limit - 1].id if len(rows) > limit else None,
    )


@router.post("/{contact_id}/activities", status_code=201, response_model=crm.ActivityView)
async def add_activity(
    contact_id: uuid.UUID,
    body: crm.ActivityInput,
    member: CurrentMember,
    db: Session,
):
    return await crm.add_activity(db, member, contact_id, body)


@router.patch("/{contact_id}/activities/{activity_id}", response_model=crm.ActivityView)
async def toggle_task(
    contact_id: uuid.UUID,
    activity_id: uuid.UUID,
    body: crm.TaskUpdate,
    member: CurrentMember,
    db: Session,
):
    return await crm.toggle_task(db, member, contact_id, activity_id, body)
