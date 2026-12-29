"""API de seguimiento automático comercial (/followups)."""

import uuid
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import Factory, current_member
from app.db.session import tenant_session
from app.services import followups, members
from app.services.members import Member

router = APIRouter(prefix="/followups", tags=["seguimientos"])
CurrentMember = Annotated[Member, Depends(current_member)]
Limit = Annotated[int, Query(ge=1, le=200)]


async def followups_session(member: CurrentMember, factory: Factory) -> AsyncIterator[AsyncSession]:
    try:
        async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
            yield session
    except members.NotFoundError as exc:
        raise HTTPException(404, str(exc) or "No encontramos ese seguimiento o regla") from exc
    except members.PermissionDeniedError as exc:
        raise HTTPException(403, str(exc)) from exc
    except members.ConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except members.InvalidInputError as exc:
        raise HTTPException(422, str(exc)) from exc


Session = Annotated[AsyncSession, Depends(followups_session, scope="function")]


@router.get("/counts", response_model=followups.FollowupCounts)
async def get_counts(db: Session):
    return await followups.get_counts(db)


@router.get("/rules", response_model=list[followups.FollowupRuleView])
async def list_rules(db: Session):
    return await followups.list_rules(db)


@router.post("/rules", status_code=201, response_model=followups.FollowupRuleView)
async def create_rule(
    body: followups.FollowupRuleInput, member: CurrentMember, db: Session
):
    return await followups.create_rule(db, member, body)


@router.patch("/rules/{rule_id}", response_model=followups.FollowupRuleView)
async def update_rule(
    rule_id: uuid.UUID,
    body: followups.FollowupRulePatch,
    member: CurrentMember,
    db: Session,
):
    return await followups.update_rule(db, member, rule_id, body)


@router.delete("/rules/{rule_id}", status_code=204)
async def delete_rule(rule_id: uuid.UUID, member: CurrentMember, db: Session) -> None:
    await followups.delete_rule(db, member, rule_id)


@router.post("/pause-all", response_model=followups.PauseAllResult)
async def pause_all(member: CurrentMember, db: Session):
    return await followups.pause_all(db, member)


@router.get("", response_model=list[followups.FollowupJobView])
async def list_jobs(
    db: Session,
    status: followups.FollowupStatus | None = None,
    rule_id: uuid.UUID | None = None,
    channel: followups.ChannelName | None = None,
    contact_id: uuid.UUID | None = None,
    conversation_id: uuid.UUID | None = None,
    opportunity_id: uuid.UUID | None = None,
    limit: Limit = 100,
):
    return await followups.list_jobs(
        db,
        status=status,
        rule_id=rule_id,
        channel=channel,
        contact_id=contact_id,
        conversation_id=conversation_id,
        opportunity_id=opportunity_id,
        limit=limit,
    )


@router.post("/{job_id}/approve", response_model=followups.FollowupJobView)
async def approve_job(
    job_id: uuid.UUID,
    body: followups.ApproveFollowupInput,
    member: CurrentMember,
    db: Session,
):
    return await followups.approve_job(db, member, job_id, body)


@router.post("/{job_id}/cancel", response_model=followups.FollowupJobView)
async def cancel_job(
    job_id: uuid.UUID,
    member: CurrentMember,
    db: Session,
    body: followups.CancelFollowupInput | None = None,
):
    return await followups.cancel_job(db, member, job_id, body)
