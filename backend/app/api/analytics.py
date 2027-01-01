"""API de analíticas comerciales (/analytics) — Fase 2 Módulo 07."""

import uuid
from collections.abc import AsyncIterator
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import Factory, current_member
from app.db.session import tenant_session
from app.services import analytics, members
from app.services.members import Member

router = APIRouter(prefix="/analytics", tags=["analiticas"])
CurrentMember = Annotated[Member, Depends(current_member)]


async def analytics_session(member: CurrentMember, factory: Factory) -> AsyncIterator[AsyncSession]:
    try:
        async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
            yield session
    except members.PermissionDeniedError as exc:
        raise HTTPException(403, str(exc)) from exc
    except members.InvalidInputError as exc:
        raise HTTPException(422, str(exc)) from exc


Session = Annotated[AsyncSession, Depends(analytics_session, scope="function")]


@router.get("/commercial", response_model=analytics.CommercialAnalyticsReport)
async def get_commercial_analytics(
    db: Session,
    member: CurrentMember,
    date_from: date | None = None,
    date_to: date | None = None,
    pipeline_id: uuid.UUID | None = None,
    channel: analytics.ChannelFilter | None = None,
    owner_user_id: uuid.UUID | None = None,
    agent_id: uuid.UUID | None = None,
) -> analytics.CommercialAnalyticsReport:
    return await analytics.build_commercial_report(
        db,
        tenant_id=member.tenant_id,
        date_from=date_from,
        date_to=date_to,
        pipeline_id=pipeline_id,
        channel=channel,
        owner_user_id=owner_user_id,
        agent_id=agent_id,
    )
