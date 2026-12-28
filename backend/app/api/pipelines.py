"""API de embudos de ventas y oportunidades comerciales (/pipelines)."""

import uuid
from collections.abc import AsyncIterator
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import Factory, current_member
from app.db.session import tenant_session
from app.services import members, pipelines
from app.services.members import Member

router = APIRouter(prefix="/pipelines", tags=["embudos"])
CurrentMember = Annotated[Member, Depends(current_member)]
Limit = Annotated[int, Query(ge=1, le=200)]


async def pipelines_session(member: CurrentMember, factory: Factory) -> AsyncIterator[AsyncSession]:
    try:
        async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
            yield session
    except members.NotFoundError as exc:
        raise HTTPException(404, "No encontramos ese embudo, etapa u oportunidad") from exc
    except members.PermissionDeniedError as exc:
        raise HTTPException(403, str(exc)) from exc
    except members.ConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except members.InvalidInputError as exc:
        raise HTTPException(422, str(exc)) from exc


Session = Annotated[AsyncSession, Depends(pipelines_session, scope="function")]


@router.get("", response_model=list[pipelines.PipelineView])
async def list_pipelines(db: Session, include_archived: bool = False):
    return await pipelines.list_pipelines(db, include_archived=include_archived)


@router.post("", status_code=201, response_model=pipelines.PipelineView)
async def create_pipeline(body: pipelines.PipelineInput, member: CurrentMember, db: Session):
    return await pipelines.create_pipeline(db, member, body)


@router.post("/reorder", response_model=list[pipelines.PipelineView])
async def reorder_pipelines(body: pipelines.ReorderInput, member: CurrentMember, db: Session):
    return await pipelines.reorder_pipelines(db, member, body)


@router.get("/opportunities", response_model=list[pipelines.OpportunityView])
async def list_opportunities(
    db: Session,
    pipeline_id: uuid.UUID | None = None,
    stage_id: uuid.UUID | None = None,
    owner_user_id: uuid.UUID | None = None,
    status: pipelines.OpportunityStatus | None = None,
    origin: pipelines.OpportunityOrigin | None = None,
    contact_id: uuid.UUID | None = None,
    conversation_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    q: str = "",
    limit: Limit = 100,
):
    return await pipelines.list_opportunities(
        db,
        pipeline_id=pipeline_id,
        stage_id=stage_id,
        owner_user_id=owner_user_id,
        status=status,
        origin=origin,
        contact_id=contact_id,
        conversation_id=conversation_id,
        date_from=date_from,
        date_to=date_to,
        q=q,
        limit=limit,
    )


@router.post("/opportunities", status_code=201, response_model=pipelines.OpportunityDetail)
async def create_opportunity(body: pipelines.OpportunityCreate, member: CurrentMember, db: Session):
    return await pipelines.create_opportunity(db, member, body)


@router.get("/opportunities/{opportunity_id}", response_model=pipelines.OpportunityDetail)
async def get_opportunity(opportunity_id: uuid.UUID, db: Session):
    return await pipelines.get_opportunity_detail(db, opportunity_id)


@router.patch("/opportunities/{opportunity_id}", response_model=pipelines.OpportunityDetail)
async def update_opportunity(
    opportunity_id: uuid.UUID,
    body: pipelines.OpportunityPatch,
    member: CurrentMember,
    db: Session,
):
    return await pipelines.update_opportunity(db, member, opportunity_id, body)


@router.patch("/{pipeline_id}", response_model=pipelines.PipelineView)
async def update_pipeline(
    pipeline_id: uuid.UUID,
    body: pipelines.PipelinePatch,
    member: CurrentMember,
    db: Session,
):
    return await pipelines.update_pipeline(db, member, pipeline_id, body)


@router.post("/{pipeline_id}/stages", status_code=201, response_model=pipelines.StageView)
async def create_stage(
    pipeline_id: uuid.UUID,
    body: pipelines.StageInput,
    member: CurrentMember,
    db: Session,
):
    return await pipelines.create_stage(db, member, pipeline_id, body)


@router.patch("/{pipeline_id}/stages/{stage_id}", response_model=pipelines.StageView)
async def update_stage(
    pipeline_id: uuid.UUID,
    stage_id: uuid.UUID,
    body: pipelines.StagePatch,
    member: CurrentMember,
    db: Session,
):
    return await pipelines.update_stage(db, member, pipeline_id, stage_id, body)


@router.delete("/{pipeline_id}/stages/{stage_id}", status_code=204)
async def delete_stage(
    pipeline_id: uuid.UUID,
    stage_id: uuid.UUID,
    member: CurrentMember,
    db: Session,
) -> None:
    await pipelines.delete_stage(db, member, pipeline_id, stage_id)
