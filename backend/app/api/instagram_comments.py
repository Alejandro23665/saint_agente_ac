"""API de gestión de comentarios de Instagram (/instagram/comments)."""

import uuid
from collections.abc import AsyncIterator
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import Factory, current_member
from app.db.session import tenant_session
from app.services import instagram_comments, members
from app.services.members import Member

router = APIRouter(prefix="/instagram/comments", tags=["instagram_comentarios"])
CurrentMember = Annotated[Member, Depends(current_member)]
Limit = Annotated[int, Query(ge=1, le=200)]


async def ig_comments_session(
    member: CurrentMember, factory: Factory
) -> AsyncIterator[AsyncSession]:
    try:
        async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
            yield session
    except members.NotFoundError as exc:
        raise HTTPException(404, str(exc) or "No encontramos ese comentario") from exc
    except members.PermissionDeniedError as exc:
        raise HTTPException(403, str(exc)) from exc
    except members.ConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except members.InvalidInputError as exc:
        raise HTTPException(422, str(exc)) from exc


Session = Annotated[AsyncSession, Depends(ig_comments_session, scope="function")]


@router.get("", response_model=list[instagram_comments.CommentView])
async def list_comments(
    db: Session,
    channel_instance_id: uuid.UUID | None = None,
    status: instagram_comments.CommentStatus | None = None,
    needs_attention: bool | None = None,
    assigned_user_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: Limit = 100,
):
    return await instagram_comments.list_comments(
        db,
        channel_instance_id=channel_instance_id,
        status=status,
        needs_attention=needs_attention,
        assigned_user_id=assigned_user_id,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
    )


@router.get("/{comment_id}", response_model=instagram_comments.CommentDetailView)
async def get_comment(comment_id: uuid.UUID, db: Session):
    return await instagram_comments.get_comment_detail(db, comment_id)


@router.patch("/{comment_id}", response_model=instagram_comments.CommentDetailView)
async def update_comment(
    comment_id: uuid.UUID,
    body: instagram_comments.CommentUpdateInput,
    member: CurrentMember,
    db: Session,
):
    return await instagram_comments.update_comment(db, member, comment_id, body)


@router.post("/{comment_id}/ai-draft", response_model=instagram_comments.CommentDetailView)
async def generate_ai_draft(
    comment_id: uuid.UUID, member: CurrentMember, db: Session
):
    return await instagram_comments.generate_ai_draft(db, member, comment_id)


@router.post("/{comment_id}/reply", response_model=instagram_comments.CommentDetailView)
async def send_public_reply(
    comment_id: uuid.UUID,
    body: instagram_comments.CommentReplyInput,
    member: CurrentMember,
    db: Session,
):
    return await instagram_comments.send_reply(db, member, comment_id, "public", body)


@router.post("/{comment_id}/private-reply", response_model=instagram_comments.CommentDetailView)
async def send_private_reply(
    comment_id: uuid.UUID,
    body: instagram_comments.CommentReplyInput,
    member: CurrentMember,
    db: Session,
):
    return await instagram_comments.send_reply(db, member, comment_id, "private", body)
