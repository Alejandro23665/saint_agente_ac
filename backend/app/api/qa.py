"""API del Módulo 05: control de calidad del agente (/qa)."""

import uuid
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import Factory, current_member
from app.core.config import get_settings
from app.db.session import tenant_session
from app.integrations.embeddings import OpenRouterEmbedder
from app.integrations.llm import build_llm
from app.models import (
    QAEvaluationResult,
    QAEvaluationRun,
    QAFeedback,
    QAImprovementProposal,
)
from app.services import members, qa
from app.services.members import Member

router = APIRouter(prefix="/qa", tags=["calidad"])
CurrentMember = Annotated[Member, Depends(current_member)]
Limit = Annotated[int, Query(ge=1, le=100)]


async def qa_session(member: CurrentMember, factory: Factory) -> AsyncIterator[AsyncSession]:
    try:
        async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
            yield session
    except members.NotFoundError as exc:
        raise HTTPException(404, "No encontramos ese elemento de calidad") from exc
    except members.PermissionDeniedError as exc:
        raise HTTPException(403, str(exc)) from exc
    except members.ConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except members.InvalidInputError as exc:
        raise HTTPException(422, str(exc)) from exc


Session = Annotated[AsyncSession, Depends(qa_session, scope="function")]


@router.get("/cases", response_model=list[qa.TestCaseView])
async def list_cases(db: Session):
    return await qa.list_cases(db)


@router.post("/cases", status_code=201, response_model=qa.TestCaseView)
async def create_case(body: qa.TestCaseInput, member: CurrentMember, db: Session):
    return await qa.create_case(db, member, body)


@router.patch("/cases/{case_id}", response_model=qa.TestCaseView)
async def update_case(
    case_id: uuid.UUID, body: qa.TestCasePatch, member: CurrentMember, db: Session
):
    return await qa.update_case(db, member, case_id, body)


@router.delete("/cases/{case_id}", status_code=204)
async def delete_case(case_id: uuid.UUID, member: CurrentMember, db: Session) -> None:
    await qa.delete_case(db, member, case_id)


@router.get("/evaluations", response_model=list[qa.EvaluationRunView])
async def list_evaluations(db: Session, limit: Limit = 30):
    return list(
        await db.scalars(
            select(QAEvaluationRun)
            .order_by(QAEvaluationRun.created_at.desc(), QAEvaluationRun.id.desc())
            .limit(limit)
        )
    )


@router.post("/evaluations", status_code=201, response_model=qa.EvaluationRunDetail)
async def run_evaluation(
    body: qa.EvaluationRunInput,
    member: CurrentMember,
    factory: Factory,
    db: Session,
):
    settings = get_settings()
    llm = build_llm(settings)
    embedder = OpenRouterEmbedder.from_settings(settings)
    try:
        run, results = await qa.run_evaluation(
            db, member, body, llm=llm, embedder=embedder, factory=factory
        )
    finally:
        if llm is not None:
            await llm.aclose()
        if embedder is not None:
            await embedder.aclose()
    return qa.EvaluationRunDetail(
        **qa.EvaluationRunView.model_validate(run).model_dump(),
        results=[qa.EvaluationResultView.model_validate(r) for r in results],
    )


@router.get("/evaluations/{run_id}", response_model=qa.EvaluationRunDetail)
async def get_evaluation(run_id: uuid.UUID, db: Session):
    run = await db.get(QAEvaluationRun, run_id)
    if run is None:
        raise HTTPException(404, "No encontramos esa evaluación")
    results = list(
        await db.scalars(
            select(QAEvaluationResult)
            .where(QAEvaluationResult.run_id == run_id)
            .order_by(QAEvaluationResult.case_name.asc())
        )
    )
    return qa.EvaluationRunDetail(
        **qa.EvaluationRunView.model_validate(run).model_dump(),
        results=[qa.EvaluationResultView.model_validate(r) for r in results],
    )


@router.get("/compare", response_model=qa.VersionComparison)
async def compare_versions(
    db: Session,
    version_a: Annotated[int, Query(ge=1)],
    version_b: Annotated[int, Query(ge=1)],
):
    return await qa.compare_versions(db, version_a, version_b)


@router.get("/feedback", response_model=list[qa.FeedbackView])
async def list_feedback(db: Session, rating: qa.Rating | None = None, limit: Limit = 50):
    query = select(QAFeedback)
    if rating is not None:
        query = query.where(QAFeedback.rating == rating)
    query = query.order_by(QAFeedback.created_at.desc(), QAFeedback.id.desc()).limit(limit)
    return list(await db.scalars(query))


@router.post("/feedback", status_code=201, response_model=qa.FeedbackView)
async def add_feedback(body: qa.FeedbackInput, member: CurrentMember, db: Session):
    return await qa.add_feedback(db, member, body)


@router.get("/proposals", response_model=list[qa.ProposalView])
async def list_proposals(db: Session, status: qa.ProposalStatus | None = None, limit: Limit = 50):
    query = select(QAImprovementProposal)
    if status is not None:
        query = query.where(QAImprovementProposal.status == status)
    query = query.order_by(
        QAImprovementProposal.created_at.desc(), QAImprovementProposal.id.desc()
    ).limit(limit)
    return list(await db.scalars(query))


@router.post("/proposals", status_code=201, response_model=qa.ProposalView)
async def create_proposal(body: qa.ProposalInput, member: CurrentMember, db: Session):
    return await qa.create_proposal(db, member, body)


@router.post("/proposals/{proposal_id}/approve", response_model=qa.ProposalView)
async def approve_proposal(
    proposal_id: uuid.UUID, member: CurrentMember, factory: Factory, db: Session
):
    return await qa.review_proposal(db, member, proposal_id, approve=True, factory=factory)


@router.post("/proposals/{proposal_id}/reject", response_model=qa.ProposalView)
async def reject_proposal(
    proposal_id: uuid.UUID, member: CurrentMember, factory: Factory, db: Session
):
    return await qa.review_proposal(db, member, proposal_id, approve=False, factory=factory)
