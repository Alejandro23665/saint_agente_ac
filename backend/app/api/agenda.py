"""API privada para servicios, disponibilidad y citas."""

import uuid
from collections.abc import AsyncIterator
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import Factory, current_member
from app.db.session import tenant_session
from app.models import AgendaSettings, Tenant
from app.services import agenda, members

router = APIRouter(prefix="/appointments", tags=["agenda"])
Member = Annotated[members.Member, Depends(current_member)]


async def agenda_session(member: Member, factory: Factory) -> AsyncIterator[AsyncSession]:
    try:
        async with tenant_session(member.tenant_id, member.user_id, factory=factory) as db:
            yield db
    except members.NotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except members.PermissionDeniedError as exc:
        raise HTTPException(403, str(exc)) from exc
    except members.InvalidInputError as exc:
        raise HTTPException(422, str(exc)) from exc
    except members.ConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except IntegrityError as exc:
        raise HTTPException(409, "La operación entra en conflicto con los datos actuales") from exc


Session = Annotated[AsyncSession, Depends(agenda_session, scope="function")]


async def _tenant(db: Session, member: Member) -> Tenant:
    tenant = await db.get(Tenant, member.tenant_id)
    if not tenant or not tenant.is_active or tenant.deleted_at:
        raise HTTPException(403, "Negocio no disponible")
    return tenant


Business = Annotated[Tenant, Depends(_tenant)]


@router.get("/settings", response_model=agenda.SettingsView)
async def get_settings(db: Session, tenant: Business, member: Member):
    return await agenda.get_settings(db, tenant, member)


@router.put("/settings", response_model=agenda.SettingsView)
async def save_settings(body: agenda.SettingsInput, db: Session, tenant: Business, member: Member):
    return await agenda.save_settings(db, tenant, member, body)


@router.get("/services", response_model=list[agenda.ServiceView])
async def services(db: Session, tenant: Business):
    return await agenda.list_services(db, tenant.id)


@router.post("/services", status_code=201, response_model=agenda.ServiceView)
async def create_service(body: agenda.ServiceInput, db: Session, tenant: Business, member: Member):
    return await agenda.save_service(db, tenant, member, body)


@router.put("/services/{service_id}", response_model=agenda.ServiceView)
async def edit_service(
    service_id: uuid.UUID, body: agenda.ServiceInput, db: Session, tenant: Business, member: Member
):
    return await agenda.save_service(db, tenant, member, body, service_id)


@router.post("/services/{service_id}/archive", response_model=agenda.ServiceView)
async def archive(service_id: uuid.UUID, db: Session, tenant: Business, member: Member):
    return await agenda.archive_service(db, tenant, member, service_id)


@router.get("/slots", response_model=list[agenda.Slot])
async def slots(
    db: Session,
    tenant: Business,
    service_id: uuid.UUID,
    day: date,
    appointment_id: uuid.UUID | None = None,
):
    service = await agenda.get_service(db, tenant.id, service_id)
    if appointment_id:
        await agenda.appointment_for(db, tenant.id, appointment_id)
    config = await db.get(AgendaSettings, tenant.id)
    return await agenda.available(db, tenant, config, service, day, exclude=appointment_id)


@router.get("", response_model=agenda.Page)
async def list_appointments(
    db: Session,
    tenant: Business,
    contact_id: uuid.UUID | None = None,
    conversation_id: uuid.UUID | None = None,
    service_id: uuid.UUID | None = None,
    status: agenda.Status | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    period: Literal["all", "upcoming", "past"] = "upcoming",
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
):
    if contact_id:
        await agenda.contact_for(db, tenant.id, contact_id)
    if date_to == date.max:
        raise HTTPException(422, "Fecha final fuera de rango")
    return await agenda.list_appointments(
        db,
        tenant,
        contact_id=contact_id,
        conversation_id=conversation_id,
        service_id=service_id,
        status=status,
        date_from=date_from,
        date_to=date_to,
        period=period,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=agenda.Detail, status_code=201)
async def create(body: agenda.AppointmentCreate, db: Session, tenant: Business, member: Member):
    a = await agenda.create(db, tenant, body, user_id=member.user_id)
    return await agenda.detail(db, tenant.id, a)


@router.get("/{appointment_id}", response_model=agenda.Detail)
async def get_appointment(appointment_id: uuid.UUID, db: Session, tenant: Business):
    return await agenda.detail(
        db, tenant.id, await agenda.appointment_for(db, tenant.id, appointment_id)
    )


@router.put("/{appointment_id}/schedule", response_model=agenda.Detail)
async def reschedule(
    appointment_id: uuid.UUID,
    body: agenda.Reschedule,
    db: Session,
    tenant: Business,
    member: Member,
):
    a = await agenda.reschedule(db, tenant, member, appointment_id, body)
    return await agenda.detail(db, tenant.id, a)


@router.put("/{appointment_id}/status", response_model=agenda.Detail)
async def status(
    appointment_id: uuid.UUID,
    body: agenda.StatusChange,
    db: Session,
    tenant: Business,
    member: Member,
):
    a = await agenda.change_status(db, tenant, member, appointment_id, body)
    return await agenda.detail(db, tenant.id, a)
