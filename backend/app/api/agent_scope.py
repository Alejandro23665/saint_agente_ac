"""Select a profile for this request after checking business membership."""

from dataclasses import replace
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Query
from sqlalchemy import select

from app.api.auth import Factory, current_member
from app.db.session import tenant_session
from app.models import Agent
from app.services.members import Member


async def scoped_member(
    member: Annotated[Member, Depends(current_member)],
    factory: Factory,
    profile_id: Annotated[UUID | None, Query(alias="agent_id")] = None,
) -> Member:
    if profile_id is None:
        return member
    async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
        exists = await session.scalar(
            select(Agent.id).where(Agent.tenant_id == member.tenant_id, Agent.id == profile_id)
        )
    if exists is None:
        raise HTTPException(404, "Ese agente no existe")
    return replace(member, agent_id=profile_id)
