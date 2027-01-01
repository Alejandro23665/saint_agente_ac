"""API del motor de reglas y acciones (/rules)."""

import uuid
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import Factory, current_member
from app.core import events
from app.core.queue import enqueue_outbound
from app.db.session import tenant_session
from app.models import Agent, RuleExecution
from app.services import members, rules
from app.services.conversation_intelligence import custom_intents_for
from app.services.members import Member

router = APIRouter(prefix="/rules", tags=["reglas"])
CurrentMember = Annotated[Member, Depends(current_member)]
Limit = Annotated[int, Query(ge=1, le=100)]


async def rules_session(member: CurrentMember, factory: Factory) -> AsyncIterator[AsyncSession]:
    try:
        async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
            yield session
    except members.NotFoundError as exc:
        raise HTTPException(404, "No encontramos esa regla o ejecución") from exc
    except members.PermissionDeniedError as exc:
        raise HTTPException(403, str(exc)) from exc
    except members.ConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except members.InvalidInputError as exc:
        raise HTTPException(422, str(exc)) from exc


Session = Annotated[AsyncSession, Depends(rules_session, scope="function")]


@router.get("/catalog")
async def get_catalog(_member: CurrentMember) -> dict:
    return rules.catalog()


@router.get("/intent-options", response_model=dict[str, str])
async def list_custom_intents(member: CurrentMember, db: Session) -> dict[str, str]:
    profiles = await db.scalars(
        select(Agent)
        .where(Agent.tenant_id == member.tenant_id, Agent.intent_categories.is_not(None))
        .order_by(Agent.name, Agent.id)
    )
    return {
        key: f"{intent['label']} ({profile.name})"
        for profile in profiles
        for key, intent in custom_intents_for(profile).items()
        if not intent["removed"]
    }


@router.get("", response_model=list[rules.RuleView])
async def list_rules(db: Session):
    return await rules.list_rules(db)


@router.post("", status_code=201, response_model=rules.RuleView)
async def create_rule(body: rules.RuleInput, member: CurrentMember, db: Session):
    return await rules.create_rule(db, member, body)


@router.get("/executions", response_model=list[rules.ExecutionView])
async def list_executions(
    db: Session,
    rule_id: uuid.UUID | None = None,
    status: rules.ExecutionStatus | None = None,
    conversation_id: uuid.UUID | None = None,
    limit: Limit = 50,
):
    query = select(RuleExecution)
    if rule_id is not None:
        query = query.where(RuleExecution.rule_id == rule_id)
    if status is not None:
        query = query.where(RuleExecution.status == status)
    if conversation_id is not None:
        query = query.where(RuleExecution.conversation_id == conversation_id)
    query = query.order_by(RuleExecution.created_at.desc(), RuleExecution.id.desc()).limit(limit)
    return list(await db.scalars(query))


@router.post("/executions/{execution_id}/approve", response_model=rules.ExecutionView)
async def approve_execution(
    execution_id: uuid.UUID,
    request: Request,
    member: CurrentMember,
    db: Session,
):
    execution, outbound_id = await rules.approve_execution(db, member, execution_id)
    queue = getattr(request.app.state, "queue", None)
    redis = getattr(request.app.state, "redis", None)
    if outbound_id is not None and queue is not None:
        await enqueue_outbound(queue, outbound_id, member.tenant_id)
    if execution.conversation_id is not None and redis is not None:
        await events.publish(
            redis,
            member.tenant_id,
            events.CONVERSATION_CHANGED,
            conversation_id=execution.conversation_id,
        )
    return execution


@router.post("/executions/{execution_id}/reject", response_model=rules.ExecutionView)
async def reject_execution(
    execution_id: uuid.UUID,
    member: CurrentMember,
    db: Session,
):
    return await rules.reject_execution(db, member, execution_id)


@router.get("/{rule_id}", response_model=rules.RuleView)
async def get_rule(rule_id: uuid.UUID, db: Session):
    return await rules.get_rule(db, rule_id)


@router.patch("/{rule_id}", response_model=rules.RuleView)
async def update_rule(
    rule_id: uuid.UUID,
    body: rules.RulePatch,
    member: CurrentMember,
    db: Session,
):
    return await rules.update_rule(db, member, rule_id, body)


@router.delete("/{rule_id}", status_code=204)
async def delete_rule(rule_id: uuid.UUID, member: CurrentMember, db: Session) -> None:
    await rules.delete_rule(db, member, rule_id)


@router.post("/{rule_id}/simulate", response_model=rules.SimulationResult)
async def simulate_rule(
    rule_id: uuid.UUID,
    body: rules.SimulationInput,
    db: Session,
):
    rule = await rules.get_rule(db, rule_id)
    return rules.simulate_rule(rule, body)
