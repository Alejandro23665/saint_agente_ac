"""Rutas del agente de IA y del horario del negocio activo.

- GET   /agent                           instrucciones actuales del bot
- PATCH /agent                           cambiar nombre o instrucciones (versión nueva)
- GET   /agent/default-instructions      las instrucciones de fábrica (para restablecer)
- GET   /agent/versions                  historial de instrucciones
- POST  /agent/versions/{n}/restore      volver a una versión anterior
- GET   /hours                           horario de atención y si está abierto ahora
- PUT   /hours                           guardar el horario

Qué puede hacer cada rol: ver services/agent_settings.py.
"""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select

from app.api.agent_scope import scoped_member
from app.api.auth import Factory, client_ip
from app.core.config import get_settings
from app.core.rate_limit import enforce_rate_limit, redis_from
from app.db.session import tenant_session
from app.integrations.embeddings import OpenRouterEmbedder
from app.integrations.llm import LLMError, build_llm
from app.models import Agent, CatalogItem, Tenant
from app.services import agent_settings, agents, audit, catalog, knowledge, members, usage
from app.services.agent_settings import MAX_HANDOFF, MAX_INSTRUCTIONS, MAX_RULES
from app.services.conversation_intelligence import INTENTS, categories_for, custom_intents_for
from app.services.members import Member, can_edit_tenant
from app.services.subscription import can_bot_answer

router = APIRouter(tags=["agente y horario"])

CurrentMember = Annotated[Member, Depends(scoped_member)]


class AgentOut(BaseModel):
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
    can_edit: bool


class AgentUpdateIn(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    instructions: str | None = Field(default=None, max_length=MAX_INSTRUCTIONS + 200)
    tone: str | None = Field(default=None, max_length=40)
    use_emojis: bool | None = None
    rules: str | None = Field(default=None, max_length=MAX_RULES + 200)
    handoff_instructions: str | None = Field(default=None, max_length=MAX_HANDOFF + 200)


class AgentCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class AgentActivationIn(BaseModel):
    expected_active_id: uuid.UUID | None


class AgentCardOut(BaseModel):
    id: uuid.UUID
    name: str
    version: int
    is_active: bool
    updated_at: datetime
    can_edit: bool


class DefaultInstructionsOut(BaseModel):
    instructions: str


class VersionOut(BaseModel):
    version: int
    instructions: str
    tone: str
    use_emojis: bool
    rules: str
    handoff_instructions: str
    created_at: datetime
    created_by: str | None  # None: la versión de fábrica
    is_current: bool


class HoursIn(BaseModel):
    # {"mon": [["08:00", "18:00"]], ...}; vacío = sin horario (abierto siempre)
    days: dict[str, list[list[str]]] = Field(default_factory=dict)
    after_hours_message: str | None = Field(default=None, max_length=1000)


class HoursOut(HoursIn):
    timezone: str
    open_now: bool
    can_edit: bool


class SimulateMessageIn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class AgentSimulateIn(BaseModel):
    messages: list[SimulateMessageIn] = Field(min_length=1, max_length=20)


class AgentSimulateOut(BaseModel):
    reply: str
    handoff: bool = False
    handoff_note: str | None = None
    sources_used: int = 0


class IntentCategory(BaseModel):
    id: str
    label: str
    enabled: bool
    description: str | None = None
    example: str | None = None


class IntentSettingsOut(BaseModel):
    categories: list[IntentCategory]
    can_edit: bool
    removed: list[str]


IntentLabel = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=70)]
CustomIntentId = Annotated[str, StringConstraints(pattern=r"^custom_[0-9a-f]{32}$")]
MAX_CUSTOM_INTENTS = 40
MAX_INTENT_CHANGES = len(INTENTS) - 1 + MAX_CUSTOM_INTENTS


class CustomIntentIn(BaseModel):
    label: IntentLabel
    description: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)
    ]
    example: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""
    enabled: bool


class IntentSettingsIn(BaseModel):
    enabled: dict[str, IntentLabel] = Field(max_length=len(INTENTS) - 1)
    removed: set[str] = Field(default_factory=set, max_length=MAX_INTENT_CHANGES)
    restored: set[str] = Field(default_factory=set, max_length=MAX_INTENT_CHANGES)
    custom: dict[CustomIntentId, CustomIntentIn] = Field(
        default_factory=dict, max_length=MAX_CUSTOM_INTENTS,
    )


def _removed_intents(agent: Agent) -> set[str]:
    return {
        key for key, label in (agent.intent_categories or {}).items()
        if label is None and key in INTENTS and key != "unknown"
    } | {key for key, intent in custom_intents_for(agent).items() if intent["removed"]}


def _intent_settings(tenant: Tenant, member: Member, agent: Agent) -> IntentSettingsOut:
    enabled = categories_for(tenant, agent)
    return IntentSettingsOut(
        categories=[
            IntentCategory(id=key, label=enabled.get(key, label), enabled=key in enabled)
            for key, label in INTENTS.items()
        ] + [
            IntentCategory(
                id=key, label=intent["label"], enabled=key in enabled,
                description=intent["description"], example=intent["example"],
            )
            for key, intent in custom_intents_for(agent).items()
        ],
        can_edit=can_edit_tenant(member.role),
        removed=sorted(_removed_intents(agent)),
    )


@router.get("/agent/intents", response_model=IntentSettingsOut, response_model_exclude_none=True)
async def list_intents(member: CurrentMember, factory: Factory) -> IntentSettingsOut:
    async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
        tenant = await session.get(Tenant, member.tenant_id)
        agent = await agents.resolve_profile(session, member.tenant_id, member.agent_id)
        return _intent_settings(tenant, member, agent)


@router.put("/agent/intents", response_model=IntentSettingsOut, response_model_exclude_none=True)
async def save_intents(
    body: IntentSettingsIn,
    member: CurrentMember,
    factory: Factory,
) -> IntentSettingsOut:
    if not can_edit_tenant(member.role):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Tu rol no permite configurar intenciones")
    if (
        body.enabled.keys() - (INTENTS.keys() - {"unknown"})
        or body.removed & (body.enabled.keys() | body.restored)
        or any(not label.isprintable() for label in body.enabled.values())
        or any(
            value and not value.isprintable()
            for intent in body.custom.values()
            for value in (intent.label, intent.description, intent.example)
        )
    ):
        raise HTTPException(422, "Revisa las categorías y sus nombres")
    async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
        tenant = await session.scalar(
            select(Tenant).where(Tenant.id == member.tenant_id).with_for_update()
        )
        agent = await agents.resolve_profile(session, member.tenant_id, member.agent_id)
        custom = custom_intents_for(agent)
        custom_ids = custom.keys() | body.custom.keys()
        if (body.removed | body.restored) - ((INTENTS.keys() - {"unknown"}) | custom_ids):
            raise HTTPException(422, "Revisa los motivos eliminados y restaurados")
        old = categories_for(tenant, agent)
        previously_removed = _removed_intents(agent)
        removed = (previously_removed | body.removed) - body.restored
        if len(custom_ids - removed) > MAX_CUSTOM_INTENTS:
            raise HTTPException(
                422, f"Este agente admite hasta {MAX_CUSTOM_INTENTS} motivos personalizados",
            )
        enabled = {key: label for key, label in body.enabled.items() if key not in removed}
        for key, intent in body.custom.items():
            custom[key] = {
                "label": intent.label, "description": intent.description, "example": intent.example,
                "enabled": intent.enabled, "removed": False,
            }
        for key in removed & custom_ids:
            custom[key] = {**custom[key], "removed": True, "enabled": False}
        for key in body.restored & custom_ids:
            custom[key] = {**custom[key], "removed": False}
        agent.intent_categories = {**enabled, **dict.fromkeys(removed - custom_ids), **custom}
        current = categories_for(tenant, agent)
        if old != current or removed != previously_removed or body.custom:
            audit.record(
                session,
                tenant_id=member.tenant_id,
                actor_user_id=member.user_id,
                action="agent.intent_categories",
                entity_type="agent",
                entity_id=agent.id,
                diff={
                    "enabled": sorted(current.keys() - {"unknown"}),
                    "removed": sorted(removed),
                    "custom": sorted(body.custom),
                },
            )
        return _intent_settings(tenant, member, agent)


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, members.ConflictError):
        return HTTPException(status.HTTP_409_CONFLICT, str(exc))
    if isinstance(exc, members.PermissionDeniedError):
        return HTTPException(status.HTTP_403_FORBIDDEN, str(exc))
    if isinstance(exc, members.InvalidInputError):
        return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc))
    return HTTPException(status.HTTP_404_NOT_FOUND, "Esa versión no existe")


ERRORS = (
    members.PermissionDeniedError,
    members.InvalidInputError,
    members.NotFoundError,
    members.ConflictError,
)


def _agent_out(member: Member, agent: agent_settings.AgentInfo) -> AgentOut:
    return AgentOut(
        id=agent.id,
        name=agent.name,
        instructions=agent.instructions,
        tone=agent.tone,
        use_emojis=agent.use_emojis,
        rules=agent.rules,
        handoff_instructions=agent.handoff_instructions,
        model=agent.model,
        version=agent.version,
        is_active=agent.is_active,
        updated_at=agent.updated_at,
        can_edit=members.can_edit_tenant(member.role),
    )


def _agent_card(member: Member, agent: agent_settings.AgentInfo) -> AgentCardOut:
    return AgentCardOut(
        id=agent.id,
        name=agent.name,
        version=agent.version,
        is_active=agent.is_active,
        updated_at=agent.updated_at,
        can_edit=members.can_edit_tenant(member.role),
    )


@router.get("/agents", response_model=list[AgentCardOut])
async def list_agents(member: CurrentMember, factory: Factory) -> list[AgentCardOut]:
    return [
        _agent_card(member, agent)
        for agent in await agent_settings.list_agents(member, factory=factory)
    ]


@router.post("/agents", response_model=AgentCardOut, status_code=status.HTTP_201_CREATED)
async def create_agent(
    body: AgentCreateIn, member: CurrentMember, factory: Factory
) -> AgentCardOut:
    try:
        agent = await agent_settings.create_agent(member, body.name, factory=factory)
    except ERRORS as exc:
        raise _http_error(exc) from exc
    return _agent_card(member, agent)


@router.post("/agents/{agent_id}/activate", response_model=AgentCardOut)
async def activate_agent(
    agent_id: uuid.UUID,
    member: CurrentMember,
    factory: Factory,
    request: Request,
    body: AgentActivationIn | None = None,
) -> AgentCardOut:
    try:
        agent = await agent_settings.set_agent_state(
            member,
            agent_id,
            active=True,
            check_current=body is not None,
            expected_active_id=body.expected_active_id if body else None,
            ip=client_ip(request),
            factory=factory,
        )
    except ERRORS as exc:
        raise _http_error(exc) from exc
    return _agent_card(member, agent)


@router.post("/agents/{agent_id}/pause", response_model=AgentCardOut)
async def pause_agent(
    agent_id: uuid.UUID,
    member: CurrentMember,
    factory: Factory,
    request: Request,
) -> AgentCardOut:
    try:
        agent = await agent_settings.set_agent_state(
            member,
            agent_id,
            active=False,
            ip=client_ip(request),
            factory=factory,
        )
    except ERRORS as exc:
        raise _http_error(exc) from exc
    return _agent_card(member, agent)


def _hours_out(member: Member, info: agent_settings.HoursInfo) -> HoursOut:
    return HoursOut(
        days=info.days,
        after_hours_message=info.after_hours_message,
        timezone=info.timezone,
        open_now=info.open_now,
        can_edit=members.can_edit_tenant(member.role),
    )


@router.get("/agent", response_model=AgentOut)
async def get_agent(member: CurrentMember, factory: Factory) -> AgentOut:
    return _agent_out(member, await agent_settings.get_agent(member, factory=factory))


@router.patch("/agent", response_model=AgentOut)
async def update_agent(
    body: AgentUpdateIn, member: CurrentMember, factory: Factory, request: Request
) -> AgentOut:
    try:
        agent = await agent_settings.update_agent(
            member,
            name=body.name,
            instructions=body.instructions,
            tone=body.tone,
            use_emojis=body.use_emojis,
            rules=body.rules,
            handoff_instructions=body.handoff_instructions,
            ip=client_ip(request),
            factory=factory,
        )
    except ERRORS as exc:
        raise _http_error(exc) from exc
    return _agent_out(member, agent)


@router.get("/agent/default-instructions", response_model=DefaultInstructionsOut)
async def default_instructions(member: CurrentMember, factory: Factory) -> DefaultInstructionsOut:
    tenant = await members.get_tenant(member, factory=factory)
    return DefaultInstructionsOut(instructions=agent_settings.default_instructions(tenant.name))


@router.get("/agent/versions", response_model=list[VersionOut])
async def list_versions(member: CurrentMember, factory: Factory) -> list[VersionOut]:
    return [
        VersionOut(
            version=v.version,
            instructions=v.instructions,
            tone=v.tone,
            use_emojis=v.use_emojis,
            rules=v.rules,
            handoff_instructions=v.handoff_instructions,
            created_at=v.created_at,
            created_by=v.created_by_name,
            is_current=v.is_current,
        )
        for v in await agent_settings.list_versions(member, factory=factory)
    ]


@router.post("/agent/versions/{version}/restore", response_model=AgentOut)
async def restore_version(
    version: int, member: CurrentMember, factory: Factory, request: Request
) -> AgentOut:
    try:
        agent = await agent_settings.restore_version(
            member, version, ip=client_ip(request), factory=factory
        )
    except ERRORS as exc:
        raise _http_error(exc) from exc
    return _agent_out(member, agent)


@router.post("/agent/simulate", response_model=AgentSimulateOut)
async def simulate_agent(
    body: AgentSimulateIn, member: CurrentMember, factory: Factory
) -> AgentSimulateOut:
    """Simula una respuesta del agente actual sin guardar conversación ni esperar debounce."""
    if body.messages[-1].role != "user":
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "El último mensaje de la prueba debe ser del cliente.",
        )

    settings = get_settings()
    llm = build_llm(settings)
    if llm is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "El modelo de IA no está configurado en el servidor.",
        )
    embedder = OpenRouterEmbedder.from_settings(settings)

    async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
        tenant = await session.get_one(Tenant, member.tenant_id)
        agent = await agents.resolve_profile(session, member.tenant_id, member.agent_id)
        agent_id = agent.id
        model, agent_prompt = agent.model, agent.system_prompt
        agent_name, agent_tone = agent.name, agent.tone
        agent_emojis, agent_rules = agent.use_emojis, agent.rules
        agent_handoff = agents.handoff_instructions_of(agent.handoff_rules)
        business_context = agents.render_business_context(tenant)
        tools = agents.build_tools(agent)
        items = await session.scalars(
            select(CatalogItem)
            .where(CatalogItem.tenant_id == member.tenant_id, CatalogItem.agent_id == agent_id)
            .order_by(CatalogItem.is_active.desc(), CatalogItem.name.asc())
            .limit(120)
        )
        catalog_context = catalog.render_catalog_context(list(items))

    question = body.messages[-1].content.strip()
    try:
        chunks = await knowledge.retrieve(
            member.tenant_id, question, embedder=embedder, agent_id=agent_id, factory=factory
        )
    except Exception:  # noqa: BLE001
        chunks = []
    finally:
        if embedder is not None and hasattr(embedder, "aclose"):
            await embedder.aclose()

    system = agents.build_system(
        agent_prompt,
        chunks,
        name=agent_name,
        tone=agent_tone,
        use_emojis=agent_emojis,
        rules=agent_rules,
        handoff_instructions=agent_handoff,
        business_context=business_context,
        catalog_context=catalog_context,
    )
    history = [{"role": m.role, "content": m.content} for m in body.messages]
    try:
        reply = await llm.reply(model=model, system=system, messages=history, tools=tools)
    except LLMError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    finally:
        if hasattr(llm, "aclose"):
            await llm.aclose()

    is_handoff = reply.tool_name == agents.HANDOFF_TOOL["name"]
    note: str | None = None
    if is_handoff and isinstance(reply.tool_input, dict):
        raw_note = str(reply.tool_input.get("motivo") or "").strip()
        note = raw_note[:300] if raw_note else None
    text = (reply.text or "").strip()
    if not text and is_handoff:
        text = "Listo, ya avisé a una persona del equipo para que te atienda."
    return AgentSimulateOut(
        reply=text or "(El agente no generó texto)",
        handoff=is_handoff,
        handoff_note=note,
        sources_used=len(chunks),
    )


@router.get("/hours", response_model=HoursOut)
async def get_hours(member: CurrentMember, factory: Factory) -> HoursOut:
    return _hours_out(member, await agent_settings.get_hours(member, factory=factory))


@router.put("/hours", response_model=HoursOut)
async def set_hours(
    body: HoursIn, member: CurrentMember, factory: Factory, request: Request
) -> HoursOut:
    try:
        info = await agent_settings.set_hours(
            member, body.days, body.after_hours_message, ip=client_ip(request), factory=factory
        )
    except ERRORS as exc:
        raise _http_error(exc) from exc
    return _hours_out(member, info)


class PanelQuestion(BaseModel):
    question: str = Field(min_length=1, max_length=300)


@router.post("/agent/navigate")
async def navigate_panel(
    body: PanelQuestion, member: CurrentMember, factory: Factory, request: Request
) -> dict[str, str]:
    """La IA solo propone un destino. La interfaz comprueba el rol y pide confirmación."""
    await enforce_rate_limit(
        redis_from(request), scope="panel_guide", key=str(member.user_id), limit=12
    )
    choices = (
        "conversaciones historial clientes soporte agenda reglas calidad agente "
        "personalidad intenciones "
        "contenido catalogo fuentes cuenta negocio horario whatsapp instagram equipo ajustes "
        "consumo pendientes resumen ficha borrador asignar cerrar tomar devolver desconocido"
    )
    async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
        tenant = await session.get_one(Tenant, member.tenant_id)
        if not await can_bot_answer(session, tenant):
            raise HTTPException(403, "La asistencia IA está pausada por suscripción.")
        model = (await agents.resolve_profile(session, member.tenant_id, member.agent_id)).model
    llm = build_llm(get_settings())
    if llm is None:
        raise HTTPException(503, "La asistencia con IA no está configurada.")
    try:
        reply = await llm.reply(
            model=model,
            system=(
                "Clasifica una petición del operador de Saint. Devuelve solo una clave exacta "
                "de la lista. Usa borrador para redactar una respuesta, ficha para el cliente "
                "actual y desconocido si no hay opción válida. Opciones: " + choices
            ),
            messages=[{"role": "user", "content": body.question}],
        )
    except LLMError as exc:
        raise HTTPException(502, "No se pudo consultar la IA.") from exc
    finally:
        await llm.aclose()
    async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
        await usage.record(
            session,
            member.tenant_id,
            llm_input_tokens=reply.input_tokens,
            llm_output_tokens=reply.output_tokens,
        )
    key = reply.text.strip().lower()
    return {"intent": key if key in choices.split() else "desconocido"}
