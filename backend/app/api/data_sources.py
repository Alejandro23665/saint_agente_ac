"""Rutas de fuentes de datos externas: /data-sources/..."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field

from app.api.agent_scope import scoped_member
from app.api.auth import Factory
from app.models import ExternalDataSource
from app.models.enums import ConnectionStatus, DataSourceEngine
from app.services import data_sources, members
from app.services.members import Member

router = APIRouter(prefix="/data-sources", tags=["data-sources"])

CurrentMember = Annotated[Member, Depends(scoped_member)]

ERRORS = (
    members.PermissionDeniedError,
    members.ConflictError,
    members.InvalidInputError,
    members.NotFoundError,
)


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, members.PermissionDeniedError):
        return HTTPException(status.HTTP_403_FORBIDDEN, str(exc))
    if isinstance(exc, members.ConflictError):
        return HTTPException(status.HTTP_409_CONFLICT, str(exc))
    if isinstance(exc, members.InvalidInputError):
        return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc))
    return HTTPException(status.HTTP_404_NOT_FOUND, str(exc))


class DataSourceOut(BaseModel):
    id: uuid.UUID
    name: str
    engine: DataSourceEngine
    url: str
    has_auth: bool
    status: ConnectionStatus
    last_error: str | None
    last_checked_at: datetime | None
    created_at: datetime
    updated_at: datetime


class DataSourceIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    engine: DataSourceEngine
    url: str = Field(min_length=1, max_length=2000)
    auth_header: str | None = Field(default=None, max_length=120)
    auth_value: str | None = Field(default=None, max_length=1000)


class SyncOut(BaseModel):
    status: ConnectionStatus
    synced_count: int
    created_count: int
    updated_count: int
    last_error: str | None
    last_checked_at: datetime | None


def _to_out(source: ExternalDataSource) -> DataSourceOut:
    return DataSourceOut(
        id=source.id,
        name=source.name,
        engine=source.engine,
        url=data_sources.masked_url(source),
        has_auth=data_sources.has_auth(source),
        status=source.status,
        last_error=source.last_error,
        last_checked_at=source.last_checked_at,
        created_at=source.created_at,
        updated_at=source.updated_at,
    )


@router.get("", response_model=list[DataSourceOut])
async def list_data_sources(
    member: CurrentMember,
    factory: Factory,
) -> list[DataSourceOut]:
    rows = await data_sources.list_sources(member, factory=factory)
    return [_to_out(row) for row in rows]


@router.post("", response_model=DataSourceOut, status_code=status.HTTP_201_CREATED)
async def create_data_source(
    body: DataSourceIn,
    member: CurrentMember,
    factory: Factory,
) -> DataSourceOut:
    try:
        source = await data_sources.create_source(
            member,
            name=body.name,
            engine=body.engine,
            url=body.url,
            auth_header=body.auth_header,
            auth_value=body.auth_value,
            factory=factory,
        )
    except ERRORS as exc:
        raise _http_error(exc) from exc
    return _to_out(source)


@router.post("/{source_id}/sync", response_model=SyncOut)
async def sync_data_source(
    source_id: uuid.UUID,
    member: CurrentMember,
    factory: Factory,
) -> SyncOut:
    try:
        res = await data_sources.sync_source(member, source_id, factory=factory)
    except ERRORS as exc:
        raise _http_error(exc) from exc
    return SyncOut(
        status=res.status,
        synced_count=res.synced_count,
        created_count=res.created_count,
        updated_count=res.updated_count,
        last_error=res.last_error,
        last_checked_at=res.last_checked_at,
    )


@router.delete("/{source_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_data_source(
    source_id: uuid.UUID,
    member: CurrentMember,
    factory: Factory,
) -> Response:
    try:
        await data_sources.delete_source(member, source_id, factory=factory)
    except ERRORS as exc:
        raise _http_error(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
