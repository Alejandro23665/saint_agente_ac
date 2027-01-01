"""El agente del negocio y su horario, desde el panel (bloque 5.5).

- Todos ven las instrucciones del agente, su historial y el horario.
- Dueño y administrador cambian las instrucciones, vuelven a una versión anterior y
  cambian el horario.

Cada cambio de instrucciones crea una versión nueva en agent_versions (con quién la hizo).
Así siempre se puede ver qué decía el bot antes y volver atrás. El bot usa la versión
nueva desde su siguiente respuesta.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.session import SessionFactory, tenant_session
from app.models import Agent, AgentVersion, Tenant, User
from app.models.enums import AgentKind
from app.services import audit, hours
from app.services.agents import (
    AGENT_TONES,
    DEFAULT_HANDOFF_INSTRUCTIONS,
    DEFAULT_MODEL,
    DEFAULT_PROMPT,
    DEFAULT_RULES,
    DEFAULT_TONE,
    handoff_instructions_of,
    resolve_profile,
)
from app.services.members import (
    ConflictError,
    InvalidInputError,
    Member,
    NotFoundError,
    PermissionDeniedError,
    can_edit_tenant,
)

Factory = async_sessionmaker[AsyncSession]

MIN_INSTRUCTIONS = 20
MAX_INSTRUCTIONS = 8000
MAX_RULES = 4000
MAX_HANDOFF = 4000
NAME_MAX = 80


@dataclass(frozen=True)
class AgentInfo:
    id: uuid.UUID
    name: str
    instructions: str
    tone: str
    use_emojis: bool
    rules: str
    handoff_instructions: str
    model: str
    version: int
    is_active: bool
    updated_at: datetime


@dataclass(frozen=True)
class VersionInfo:
    version: int
    instructions: str
    tone: str
    use_emojis: bool
    rules: str
    handoff_instructions: str
    created_at: datetime
    created_by_name: str | None
    is_current: bool


@dataclass(frozen=True)
class HoursInfo:
    timezone: str
    days: dict[str, list[list[str]]]  # vacío: no configuró horario (siempre abierto)
    after_hours_message: str | None
    open_now: bool


def _info(agent: Agent) -> AgentInfo:
    return AgentInfo(
        agent.id,
        agent.name,
        agent.system_prompt,
        agent.tone or DEFAULT_TONE,
        bool(agent.use_emojis),
        agent.rules or "",
        handoff_instructions_of(agent.handoff_rules),
        agent.model,
        agent.current_version,
        agent.is_active,
        agent.updated_at,
    )


def _require_edit(member: Member) -> None:
    if not can_edit_tenant(member.role):
        raise PermissionDeniedError("Tu rol no te permite cambiar el agente ni el horario")


async def _snapshot(session: AsyncSession, agent: Agent, created_by: uuid.UUID | None) -> None:
    session.add(
        AgentVersion(
            agent_id=agent.id,
            version=agent.current_version,
            system_prompt=agent.system_prompt,
            tone=agent.tone or DEFAULT_TONE,
            use_emojis=bool(agent.use_emojis),
            rules=agent.rules or "",
            handoff_rules=dict(agent.handoff_rules or {}),
            model=agent.model,
            temperature=agent.temperature,
            tools=agent.tools,
            created_by=created_by,
        )
    )


async def _ensure_first_version(session: AsyncSession, agent: Agent) -> None:
    """La versión con la que se creó el agente también queda en el historial."""
    exists = await session.scalar(
        select(AgentVersion.id).where(
            AgentVersion.agent_id == agent.id, AgentVersion.version == agent.current_version
        )
    )
    if exists is None:
        await _snapshot(session, agent, None)
        await session.flush()


async def get_agent(member: Member, *, factory: Factory = SessionFactory) -> AgentInfo:
    async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
        agent = await resolve_profile(session, member.tenant_id, member.agent_id)
        await session.refresh(agent)
        return _info(agent)


async def list_agents(member: Member, *, factory: Factory = SessionFactory) -> list[AgentInfo]:
    async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
        await resolve_profile(session, member.tenant_id, None)
        rows = await session.scalars(
            select(Agent)
            .where(Agent.tenant_id == member.tenant_id)
            .order_by(Agent.is_active.desc(), Agent.created_at.asc())
        )
        return [_info(agent) for agent in rows]


async def create_agent(
    member: Member,
    name: str,
    *,
    factory: Factory = SessionFactory,
) -> AgentInfo:
    _require_edit(member)
    name = " ".join(name.split())
    if not name or len(name) > NAME_MAX:
        raise InvalidInputError(f"El nombre debe tener entre 1 y {NAME_MAX} caracteres")
    async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
        await resolve_profile(session, member.tenant_id, None)
        tenant = await session.get_one(Tenant, member.tenant_id)
        agent = Agent(
            tenant_id=member.tenant_id,
            key=f"custom-{uuid.uuid4().hex}",
            name=name,
            kind=AgentKind.SPECIALIST,
            system_prompt=DEFAULT_PROMPT.format(business=tenant.name),
            tone=DEFAULT_TONE,
            use_emojis=False,
            rules=DEFAULT_RULES.strip(),
            handoff_rules={"instructions": DEFAULT_HANDOFF_INSTRUCTIONS.strip()},
            model=DEFAULT_MODEL,
            is_active=False,
            current_version=1,
        )
        session.add(agent)
        await session.flush()
        await _snapshot(session, agent, member.user_id)
        audit.record(
            session,
            tenant_id=member.tenant_id,
            actor_user_id=member.user_id,
            action="agent.create",
            entity_type="agent",
            entity_id=agent.id,
            diff={"name": name},
        )
        await session.flush()
        return _info(agent)


async def set_agent_state(
    member: Member,
    agent_id: uuid.UUID,
    *,
    active: bool,
    check_current: bool = False,
    expected_active_id: uuid.UUID | None = None,
    ip: str | None = None,
    factory: Factory = SessionFactory,
) -> AgentInfo:
    _require_edit(member)
    async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
        current = await resolve_profile(session, member.tenant_id, None)
        tenant = await session.get_one(Tenant, member.tenant_id)
        current_active_id = current.id if current.is_active else None
        if check_current and current_active_id != expected_active_id:
            raise ConflictError("El agente activo cambi?. Cierra este aviso y revisa los perfiles.")
        agent = await session.scalar(
            select(Agent)
            .where(Agent.id == agent_id, Agent.tenant_id == member.tenant_id)
            .with_for_update()
        )
        if agent is None:
            raise NotFoundError("Ese agente no existe")
        previous = tenant.active_agent_id
        if active and (previous != agent.id or not agent.is_active):
            await session.execute(
                update(Agent).where(Agent.tenant_id == member.tenant_id).values(is_active=False)
            )
            agent.is_active = True
            tenant.active_agent_id = agent.id
            audit.record(
                session,
                tenant_id=member.tenant_id,
                actor_user_id=member.user_id,
                action="agent.activate",
                entity_type="agent",
                entity_id=agent.id,
                diff={"previous_agent_id": str(previous) if previous else None},
                ip=ip,
            )
        elif not active and previous == agent.id and agent.is_active:
            agent.is_active = False
            audit.record(
                session,
                tenant_id=member.tenant_id,
                actor_user_id=member.user_id,
                action="agent.pause",
                entity_type="agent",
                entity_id=agent.id,
                ip=ip,
            )
        await session.flush()
        return _info(agent)


async def update_agent(
    member: Member,
    *,
    name: str | None = None,
    instructions: str | None = None,
    tone: str | None = None,
    use_emojis: bool | None = None,
    rules: str | None = None,
    handoff_instructions: str | None = None,
    ip: str | None = None,
    factory: Factory = SessionFactory,
) -> AgentInfo:
    _require_edit(member)
    if name is not None:
        name = " ".join(name.split())
        if not name or len(name) > NAME_MAX:
            raise InvalidInputError(f"El nombre debe tener entre 1 y {NAME_MAX} caracteres")
    if instructions is not None:
        instructions = instructions.strip()
        if not MIN_INSTRUCTIONS <= len(instructions) <= MAX_INSTRUCTIONS:
            raise InvalidInputError(
                f"Las instrucciones deben tener entre {MIN_INSTRUCTIONS} y "
                f"{MAX_INSTRUCTIONS} caracteres"
            )
    if tone is not None:
        tone = tone.strip().lower()
        if tone not in AGENT_TONES:
            raise InvalidInputError("El tono seleccionado no es válido")
    if rules is not None:
        rules = rules.strip()
        if len(rules) > MAX_RULES:
            raise InvalidInputError(f"Las reglas no pueden superar los {MAX_RULES} caracteres")
    if handoff_instructions is not None:
        handoff_instructions = handoff_instructions.strip()
        if len(handoff_instructions) > MAX_HANDOFF:
            raise InvalidInputError(
                f"Las reglas de derivación no pueden superar los {MAX_HANDOFF} caracteres"
            )

    async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
        agent = await resolve_profile(session, member.tenant_id, member.agent_id)
        agent = await session.get_one(Agent, agent.id, with_for_update=True)
        if name is not None and name != agent.name:
            audit.record(
                session,
                tenant_id=member.tenant_id,
                actor_user_id=member.user_id,
                action="agent.rename",
                entity_type="agent",
                entity_id=agent.id,
                diff={"name": [agent.name, name]},
                ip=ip,
            )
            agent.name = name

        current_handoff = handoff_instructions_of(agent.handoff_rules)
        next_instructions = instructions if instructions is not None else agent.system_prompt
        next_tone = tone if tone is not None else (agent.tone or DEFAULT_TONE)
        next_emojis = use_emojis if use_emojis is not None else bool(agent.use_emojis)
        next_rules = rules if rules is not None else (agent.rules or "")
        next_handoff = handoff_instructions if handoff_instructions is not None else current_handoff

        changed = (
            next_instructions != agent.system_prompt
            or next_tone != (agent.tone or DEFAULT_TONE)
            or next_emojis != bool(agent.use_emojis)
            or next_rules != (agent.rules or "")
            or next_handoff != current_handoff
        )
        if changed:
            next_handoff_rules = dict(agent.handoff_rules or {})
            if next_handoff:
                next_handoff_rules["instructions"] = next_handoff
            else:
                next_handoff_rules.pop("instructions", None)
            await _set_personality(
                session,
                member,
                agent,
                instructions=next_instructions,
                tone=next_tone,
                use_emojis=next_emojis,
                rules=next_rules,
                handoff_rules=next_handoff_rules,
                ip=ip,
            )
        await session.flush()
        await session.refresh(agent)
        return _info(agent)


async def _set_personality(
    session: AsyncSession,
    member: Member,
    agent: Agent,
    *,
    instructions: str,
    tone: str,
    use_emojis: bool,
    rules: str,
    handoff_rules: dict[str, object],
    ip: str | None,
) -> None:
    await _ensure_first_version(session, agent)
    previous = agent.current_version
    agent.system_prompt = instructions
    agent.tone = tone
    agent.use_emojis = use_emojis
    agent.rules = rules
    agent.handoff_rules = handoff_rules
    agent.current_version = previous + 1
    await _snapshot(session, agent, member.user_id)
    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="agent.update",
        entity_type="agent",
        entity_id=agent.id,
        diff={"version": [previous, agent.current_version]},
        ip=ip,
    )


async def list_versions(member: Member, *, factory: Factory = SessionFactory) -> list[VersionInfo]:
    """El historial de personalidad e instrucciones, la más nueva primero."""
    async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
        agent = await resolve_profile(session, member.tenant_id, member.agent_id)
        await _ensure_first_version(session, agent)
        rows = await session.execute(
            select(
                AgentVersion.version,
                AgentVersion.system_prompt,
                AgentVersion.tone,
                AgentVersion.use_emojis,
                AgentVersion.rules,
                AgentVersion.handoff_rules,
                AgentVersion.created_at,
                User.full_name,
            )
            .outerjoin(User, User.id == AgentVersion.created_by)
            .where(AgentVersion.agent_id == agent.id)
            .order_by(AgentVersion.version.desc())
        )
        return [
            VersionInfo(
                v,
                text,
                v_tone or DEFAULT_TONE,
                bool(v_emojis),
                v_rules or "",
                handoff_instructions_of(v_handoff),
                at,
                who,
                v == agent.current_version,
            )
            for v, text, v_tone, v_emojis, v_rules, v_handoff, at, who in rows
        ]


async def restore_version(
    member: Member, version: int, *, ip: str | None = None, factory: Factory = SessionFactory
) -> AgentInfo:
    """Vuelve a la personalidad e instrucciones de una versión anterior (como versión nueva)."""
    _require_edit(member)
    async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
        agent = await resolve_profile(session, member.tenant_id, member.agent_id)
        agent = await session.get_one(Agent, agent.id, with_for_update=True)
        await _ensure_first_version(session, agent)
        old = await session.scalar(
            select(AgentVersion).where(
                AgentVersion.agent_id == agent.id, AgentVersion.version == version
            )
        )
        if old is None:
            raise NotFoundError
        old_tone = old.tone or DEFAULT_TONE
        old_emojis = bool(old.use_emojis)
        old_rules = old.rules or ""
        old_handoff = dict(old.handoff_rules or {})
        changed = (
            old.system_prompt != agent.system_prompt
            or old_tone != (agent.tone or DEFAULT_TONE)
            or old_emojis != bool(agent.use_emojis)
            or old_rules != (agent.rules or "")
            or old_handoff != dict(agent.handoff_rules or {})
        )
        if changed:
            await _set_personality(
                session,
                member,
                agent,
                instructions=old.system_prompt,
                tone=old_tone,
                use_emojis=old_emojis,
                rules=old_rules,
                handoff_rules=old_handoff,
                ip=ip,
            )
        await session.flush()
        await session.refresh(agent)
        return _info(agent)


def default_instructions(business: str) -> str:
    """Las instrucciones con las que nace el agente, para el botón "restablecer"."""
    return DEFAULT_PROMPT.format(business=business)


# --- Horario ---


def _hours_info(tenant: Tenant, now: datetime) -> HoursInfo:
    data = tenant.business_hours or {}
    return HoursInfo(
        tenant.timezone,
        data.get("days") or {},
        data.get("after_hours_message"),
        hours.is_open(data, tenant.timezone, now),
    )


async def get_hours(
    member: Member, *, now: datetime | None = None, factory: Factory = SessionFactory
) -> HoursInfo:
    async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
        tenant = await session.get_one(Tenant, member.tenant_id)
        return _hours_info(tenant, now or datetime.now().astimezone())


async def set_hours(
    member: Member,
    days: dict[str, list[list[str]]],
    after_hours_message: str | None,
    *,
    ip: str | None = None,
    factory: Factory = SessionFactory,
) -> HoursInfo:
    """Guarda el horario. Con days vacío se borra (el negocio queda abierto siempre)."""
    _require_edit(member)
    clean = hours.validate(days, after_hours_message)
    if not days:
        clean["days"] = {}  # sin horario: abierto siempre (no "cerrado todos los días")
    async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
        tenant = await session.get_one(Tenant, member.tenant_id, with_for_update=True)
        if tenant.business_hours != clean:
            audit.record(
                session,
                tenant_id=member.tenant_id,
                actor_user_id=member.user_id,
                action="tenant.hours",
                entity_type="tenant",
                entity_id=member.tenant_id,
                diff={"business_hours": [tenant.business_hours, clean]},
                ip=ip,
            )
            tenant.business_hours = clean
        await session.flush()
        return _hours_info(tenant, datetime.now().astimezone())
