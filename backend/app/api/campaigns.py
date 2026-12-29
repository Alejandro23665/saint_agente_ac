"""API de campañas y plantillas de WhatsApp (/campaigns)."""

import uuid
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import Factory, current_member
from app.db.session import tenant_session
from app.services import campaigns, members
from app.services.members import Member

router = APIRouter(prefix="/campaigns", tags=["campanas"])
CurrentMember = Annotated[Member, Depends(current_member)]
Limit = Annotated[int, Query(ge=1, le=200)]


class AudiencePreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filters: campaigns.AudienceFilters = Field(default_factory=campaigns.AudienceFilters)
    contact_cooldown_hours: int = Field(default=72, ge=1, le=720)
    max_recipients: int | None = Field(default=None, ge=1, le=100000)


async def campaigns_session(
    member: CurrentMember, factory: Factory
) -> AsyncIterator[AsyncSession]:
    try:
        async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
            yield session
    except members.NotFoundError as exc:
        raise HTTPException(404, str(exc) or "No encontramos esa campaña o plantilla") from exc
    except members.PermissionDeniedError as exc:
        raise HTTPException(403, str(exc)) from exc
    except members.ConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except members.InvalidInputError as exc:
        raise HTTPException(422, str(exc)) from exc


Session = Annotated[AsyncSession, Depends(campaigns_session, scope="function")]


@router.get("/templates", response_model=list[campaigns.TemplateView])
async def list_templates(db: Session):
    return await campaigns.list_templates(db)


@router.post("/templates", status_code=201, response_model=campaigns.TemplateView)
async def create_template(
    body: campaigns.TemplateInput, member: CurrentMember, db: Session
):
    return await campaigns.create_template(db, member, body)


@router.patch("/templates/{template_id}", response_model=campaigns.TemplateView)
async def update_template(
    template_id: uuid.UUID,
    body: campaigns.TemplatePatch,
    member: CurrentMember,
    db: Session,
):
    return await campaigns.update_template(db, member, template_id, body)


@router.delete("/templates/{template_id}", status_code=204)
async def delete_template(
    template_id: uuid.UUID, member: CurrentMember, db: Session
) -> None:
    await campaigns.delete_template(db, member, template_id)


@router.post("/templates/sync")
async def sync_templates(member: CurrentMember, db: Session):
    return await campaigns.request_meta_sync(db, member)


@router.post("/audience/preview", response_model=campaigns.AudiencePreview)
async def preview_audience(body: AudiencePreviewRequest, db: Session):
    return await campaigns.preview_audience(
        db,
        body.filters,
        cooldown_hours=body.contact_cooldown_hours,
        max_recipients=body.max_recipients,
    )


@router.get("", response_model=list[campaigns.CampaignView])
async def list_campaigns(
    db: Session,
    status: campaigns.CampaignStatus | None = None,
    limit: Limit = 100,
):
    return await campaigns.list_campaigns(db, status=status, limit=limit)


@router.post("", status_code=201, response_model=campaigns.CampaignView)
async def create_campaign(
    body: campaigns.CampaignInput, member: CurrentMember, db: Session
):
    return await campaigns.create_campaign(db, member, body)


@router.get("/{campaign_id}", response_model=campaigns.CampaignView)
async def get_campaign(campaign_id: uuid.UUID, db: Session):
    return await campaigns.get_campaign(db, campaign_id)


@router.patch("/{campaign_id}", response_model=campaigns.CampaignView)
async def update_campaign(
    campaign_id: uuid.UUID,
    body: campaigns.CampaignPatch,
    member: CurrentMember,
    db: Session,
):
    return await campaigns.update_campaign(db, member, campaign_id, body)


@router.post("/{campaign_id}/approve", response_model=campaigns.CampaignView)
async def approve_campaign(
    campaign_id: uuid.UUID, member: CurrentMember, db: Session
):
    return await campaigns.approve_campaign(db, member, campaign_id)


@router.post("/{campaign_id}/schedule", response_model=campaigns.CampaignView)
async def schedule_campaign(
    campaign_id: uuid.UUID,
    member: CurrentMember,
    db: Session,
    body: campaigns.ScheduleCampaignInput | None = None,
):
    return await campaigns.schedule_campaign(db, member, campaign_id, body)


@router.post("/{campaign_id}/pause", response_model=campaigns.CampaignView)
async def pause_campaign(
    campaign_id: uuid.UUID, member: CurrentMember, db: Session
):
    return await campaigns.pause_campaign(db, member, campaign_id)


@router.post("/{campaign_id}/cancel", response_model=campaigns.CampaignView)
async def cancel_campaign(
    campaign_id: uuid.UUID, member: CurrentMember, db: Session
):
    return await campaigns.cancel_campaign(db, member, campaign_id)


@router.get("/{campaign_id}/recipients", response_model=list[campaigns.CampaignRecipientView])
async def list_recipients(
    campaign_id: uuid.UUID,
    db: Session,
    status: campaigns.RecipientStatus | None = None,
    limit: Limit = 100,
):
    return await campaigns.list_recipients(db, campaign_id, status=status, limit=limit)
