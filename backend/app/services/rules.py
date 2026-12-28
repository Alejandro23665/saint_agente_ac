"""Motor de reglas y acciones empresariales controladas (Módulo 04).

Arquitectura extensible con:
- Registro explícito de herramientas autorizadas (AUTHORIZED_TOOLS).
- Validación estricta de argumentos y pertenencia al negocio (RLS + TenantMembership).
- Evaluación determinista por prioridad (priority ASC, created_at ASC, id ASC).
- Guardia contra recursividad y bucles infinitos (MAX_RULE_DEPTH).
- Idempotencia por clave única en rule_executions (evita tareas o respuestas duplicadas).
- Simulación sin efectos reales y confirmación humana opcional para acciones sensibles.
- Disparadores temporales de inactividad persistentes y cancelables (rule_timers).
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import and_, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.session import SessionFactory, tenant_session
from app.models import (
    Agent,
    AutomationRule,
    ChannelInstance,
    Contact,
    Conversation,
    CRMContactTag,
    CRMTag,
    HandoffEvent,
    Message,
    RuleExecution,
    RuleTimer,
    Tenant,
    TenantMembership,
)
from app.models.enums import (
    ConversationMode,
    ConversationStatus,
    HandoffReason,
    MessageDirection,
    SenderType,
)
from app.services import audit, crm, hours, pipelines, subscription
from app.services.members import (
    ConflictError,
    InvalidInputError,
    Member,
    NotFoundError,
    PermissionDeniedError,
    can_edit_tenant,
)
from app.services.outbound import queue_text

logger = logging.getLogger(__name__)

MAX_RULE_DEPTH = 1

TriggerType = Literal[
    "first_message",
    "keyword",
    "intent",
    "sentiment",
    "tag",
    "channel",
    "business_hours",
    "customer_data",
    "conversation_status",
    "inactivity",
]
ConditionLogic = Literal["all", "any"]
ConditionOperator = Literal[
    "equals",
    "not_equals",
    "contains",
    "not_contains",
    "has",
    "not_has",
    "is_empty",
    "is_not_empty",
]
ToolName = Literal[
    "send_predefined_reply",
    "reply_with_knowledge",
    "ask_customer_info",
    "update_crm_field",
    "add_tag",
    "remove_tag",
    "create_note",
    "create_task",
    "assign_owner",
    "handoff_to_human",
    "pause_automation",
    "no_reply",
    "create_or_update_opportunity",
    "move_pipeline_stage",
]
ExecutionStatus = Literal[
    "executed",
    "pending_confirmation",
    "approved",
    "rejected",
    "skipped",
    "failed",
]

# Puntos de extensión reservados para futuras fases (no se exponen como disponibles).
FUTURE_TOOL_EXTENSION_POINTS: tuple[str, ...] = (
    "schedule_appointment",
    "create_quote",
    "trigger_campaign",
)

# Herramientas autorizadas respaldadas por servicios reales de Saint.
AUTHORIZED_TOOLS: dict[str, dict[str, Any]] = {
    "send_predefined_reply": {
        "label": "Enviar respuesta predefinida",
        "category": "reply",
        "sensitive": False,
        "args": ["text"],
    },
    "reply_with_knowledge": {
        "label": "Responder con conocimiento autorizado",
        "category": "reply",
        "sensitive": False,
        "args": ["instruction"],
    },
    "ask_customer_info": {
        "label": "Solicitar información al cliente",
        "category": "reply",
        "sensitive": False,
        "args": ["prompt"],
    },
    "update_crm_field": {
        "label": "Actualizar campo autorizado del CRM",
        "category": "crm",
        "sensitive": True,
        "args": ["field", "value", "overwrite_existing"],
    },
    "add_tag": {
        "label": "Agregar etiqueta",
        "category": "crm",
        "sensitive": False,
        "args": ["tag_id"],
    },
    "remove_tag": {
        "label": "Eliminar etiqueta",
        "category": "crm",
        "sensitive": False,
        "args": ["tag_id"],
    },
    "create_note": {
        "label": "Crear nota interna",
        "category": "crm",
        "sensitive": False,
        "args": ["body"],
    },
    "create_task": {
        "label": "Crear tarea con vencimiento",
        "category": "crm",
        "sensitive": False,
        "args": ["body", "due_days"],
    },
    "assign_owner": {
        "label": "Asignar responsable",
        "category": "workflow",
        "sensitive": True,
        "args": ["user_id"],
    },
    "handoff_to_human": {
        "label": "Transferir a un asesor humano",
        "category": "workflow",
        "sensitive": False,
        "args": ["note", "message"],
    },
    "pause_automation": {
        "label": "Pausar atención automática",
        "category": "workflow",
        "sensitive": True,
        "args": ["note"],
    },
    "no_reply": {
        "label": "No responder",
        "category": "reply",
        "sensitive": False,
        "args": ["reason"],
    },
    "create_or_update_opportunity": {
        "label": "Crear oportunidad en embudo",
        "category": "sales",
        "sensitive": False,
        "args": ["pipeline_id", "stage_id", "title"],
    },
    "move_pipeline_stage": {
        "label": "Mover oportunidad a etapa",
        "category": "sales",
        "sensitive": False,
        "args": ["stage_id"],
    },
}

AUTHORIZED_CRM_FIELDS = {"name", "phone", "email", "company", "location", "status"}
REPLY_CONTROLLING_TOOLS = {
    "send_predefined_reply",
    "reply_with_knowledge",
    "ask_customer_info",
    "handoff_to_human",
    "pause_automation",
    "no_reply",
}

RuleName = Annotated[
    crm.SafeText, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]
ShortText = Annotated[
    crm.SafeText, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
]


class ConditionClause(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: TriggerType
    operator: ConditionOperator = "equals"
    value: str | int | bool | None = None
    field: str | None = Field(default=None, max_length=80)

    @model_validator(mode="after")
    def validate_clause(self) -> ConditionClause:
        if self.type == "customer_data" and not self.field:
            raise ValueError("Las condiciones sobre datos del cliente requieren indicar el campo")
        if self.type == "business_hours" and self.value not in ("open", "closed"):
            raise ValueError("La condición de horario debe ser 'open' o 'closed'")
        if self.type == "sentiment" and self.value not in ("positive", "neutral", "negative"):
            raise ValueError("El sentimiento debe ser positive, neutral o negative")
        if self.type == "channel" and self.value not in ("whatsapp", "instagram"):
            raise ValueError("El canal debe ser whatsapp o instagram")
        if self.type == "tag" and self.value:
            uuid.UUID(str(self.value))
        return self


class ActionSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool: ToolName
    args: dict[str, Any] = Field(default_factory=dict)
    requires_confirmation: bool = False

    @model_validator(mode="after")
    def validate_args(self) -> ActionSpec:
        tool = self.tool
        args = self.args
        if tool == "send_predefined_reply":
            text_val = str(args.get("text", "")).strip()
            if not text_val or len(text_val) > 2000:
                raise ValueError("send_predefined_reply requiere 'text' (1-2000 caracteres)")
            self.args = {"text": crm.no_null_byte(text_val)}
        elif tool == "reply_with_knowledge":
            instr = str(args.get("instruction", "")).strip()
            if len(instr) > 500:
                raise ValueError("La instrucción de conocimiento no puede superar 500 caracteres")
            self.args = {"instruction": crm.no_null_byte(instr)} if instr else {}
        elif tool == "ask_customer_info":
            prompt = str(args.get("prompt", "")).strip()
            if not prompt or len(prompt) > 1000:
                raise ValueError("ask_customer_info requiere 'prompt' (1-1000 caracteres)")
            self.args = {"prompt": crm.no_null_byte(prompt)}
        elif tool == "update_crm_field":
            crm_field = str(args.get("field", "")).strip()
            if crm_field not in AUTHORIZED_CRM_FIELDS:
                raise ValueError(
                    f"Campo CRM no autorizado: {crm_field}. "
                    f"Permitidos: {', '.join(sorted(AUTHORIZED_CRM_FIELDS))}"
                )
            value = args.get("value")
            if value is None or not str(value).strip():
                raise ValueError("update_crm_field requiere un valor no vacío")
            overwrite = bool(args.get("overwrite_existing", False))
            self.args = {
                "field": crm_field,
                "value": crm.no_null_byte(str(value).strip()),
                "overwrite_existing": overwrite,
            }
        elif tool in ("add_tag", "remove_tag"):
            tag_id = str(args.get("tag_id", "")).strip()
            try:
                normalized = str(uuid.UUID(tag_id))
            except ValueError as exc:
                raise ValueError(f"{tool} requiere un tag_id válido") from exc
            self.args = {"tag_id": normalized}
        elif tool == "create_note":
            body = str(args.get("body", "")).strip()
            if not body or len(body) > 2000:
                raise ValueError("create_note requiere 'body' (1-2000 caracteres)")
            self.args = {"body": crm.no_null_byte(body)}
        elif tool == "create_task":
            body = str(args.get("body", "")).strip()
            due_days = args.get("due_days", 1)
            if not body or len(body) > 2000:
                raise ValueError("create_task requiere 'body' (1-2000 caracteres)")
            if (
                not isinstance(due_days, int)
                or isinstance(due_days, bool)
                or not (0 <= due_days <= 365)
            ):
                raise ValueError("create_task requiere 'due_days' entero entre 0 y 365")
            self.args = {"body": crm.no_null_byte(body), "due_days": due_days}
        elif tool == "assign_owner":
            user_id = str(args.get("user_id", "")).strip()
            try:
                normalized = str(uuid.UUID(user_id))
            except ValueError as exc:
                raise ValueError("assign_owner requiere un user_id válido") from exc
            self.args = {"user_id": normalized}
        elif tool == "handoff_to_human":
            note = str(args.get("note", "")).strip()[:400]
            message = str(args.get("message", "")).strip()[:1000]
            self.args = {
                "note": crm.no_null_byte(note)
                if note
                else "Transferido por regla de automatización.",
                **({"message": crm.no_null_byte(message)} if message else {}),
            }
        elif tool == "pause_automation":
            note = str(args.get("note", "")).strip()[:400]
            self.args = {
                "note": crm.no_null_byte(note)
                if note
                else "Atención automática pausada por regla.",
            }
        elif tool == "no_reply":
            reason = str(args.get("reason", "")).strip()[:300]
            self.args = {"reason": crm.no_null_byte(reason) if reason else "Suprimido por regla."}
        elif tool == "create_or_update_opportunity":
            try:
                pid = str(uuid.UUID(str(args.get("pipeline_id", "")).strip()))
                sid = str(uuid.UUID(str(args.get("stage_id", "")).strip()))
            except ValueError as exc:
                raise ValueError(
                    "create_or_update_opportunity requiere pipeline_id y stage_id válidos"
                ) from exc
            title = str(args.get("title", "")).strip()[:120]
            if not title:
                raise ValueError("create_or_update_opportunity requiere 'title'")
            self.args = {"pipeline_id": pid, "stage_id": sid, "title": crm.no_null_byte(title)}
        elif tool == "move_pipeline_stage":
            try:
                sid = str(uuid.UUID(str(args.get("stage_id", "")).strip()))
            except ValueError as exc:
                raise ValueError("move_pipeline_stage requiere un stage_id válido") from exc
            self.args = {"stage_id": sid}
        return self


class RuleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: RuleName
    description: ShortText | None = None
    is_active: bool = True
    priority: int = Field(default=100, ge=1, le=10000)
    trigger_type: TriggerType
    condition_logic: ConditionLogic = "all"
    conditions: list[ConditionClause] = Field(default_factory=list, max_length=20)
    actions: list[ActionSpec] = Field(min_length=1, max_length=10)
    channels: list[Literal["whatsapp", "instagram"]] = Field(default_factory=list, max_length=2)
    agent_id: uuid.UUID | None = None
    max_executions_per_conversation: int = Field(default=1, ge=1, le=100)
    cooldown_seconds: int = Field(default=0, ge=0, le=86400)
    inactivity_minutes: int | None = Field(default=None, ge=1, le=43200)

    @model_validator(mode="after")
    def validate_rule(self) -> RuleInput:
        if self.trigger_type == "inactivity" and self.inactivity_minutes is None:
            raise ValueError("Las reglas de inactividad requieren inactivity_minutes (>= 1)")
        if self.trigger_type != "inactivity":
            self.inactivity_minutes = None
        return self


class RulePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: RuleName | None = None
    description: ShortText | None = None
    is_active: bool | None = None
    priority: int | None = Field(default=None, ge=1, le=10000)
    trigger_type: TriggerType | None = None
    condition_logic: ConditionLogic | None = None
    conditions: list[ConditionClause] | None = Field(default=None, max_length=20)
    actions: list[ActionSpec] | None = Field(default=None, min_length=1, max_length=10)
    channels: list[Literal["whatsapp", "instagram"]] | None = Field(default=None, max_length=2)
    agent_id: uuid.UUID | None = None
    max_executions_per_conversation: int | None = Field(default=None, ge=1, le=100)
    cooldown_seconds: int | None = Field(default=None, ge=0, le=86400)
    inactivity_minutes: int | None = Field(default=None, ge=1, le=43200)


class RuleView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    is_active: bool
    priority: int
    trigger_type: TriggerType
    condition_logic: ConditionLogic
    conditions: list[dict[str, Any]]
    actions: list[dict[str, Any]]
    channels: list[str]
    agent_id: uuid.UUID | None
    max_executions_per_conversation: int
    cooldown_seconds: int
    inactivity_minutes: int | None
    created_by: uuid.UUID | None
    updated_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class ExecutionView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    rule_id: uuid.UUID
    conversation_id: uuid.UUID | None
    contact_id: uuid.UUID | None
    trigger_event: str
    status: ExecutionStatus
    is_simulation: bool
    matched_conditions: list[dict[str, Any]]
    action_results: list[dict[str, Any]]
    error: str | None
    executed_by: uuid.UUID | None
    confirmed_by: uuid.UUID | None
    confirmed_at: datetime | None
    created_at: datetime


class SimulationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message_text: str = Field(default="", max_length=2000)
    is_first_message: bool = False
    intent: str = "unknown"
    sentiment: Literal["positive", "neutral", "negative"] = "neutral"
    channel: Literal["whatsapp", "instagram"] = "whatsapp"
    business_open: bool = True
    conversation_status: Literal["open", "closed"] = "open"
    conversation_mode: Literal["bot", "human"] = "bot"
    tag_ids: list[uuid.UUID] = Field(default_factory=list, max_length=40)
    customer: dict[str, Any] = Field(default_factory=dict)
    inactivity_minutes: int = Field(default=0, ge=0, le=43200)


class SimulationResult(BaseModel):
    rule_id: uuid.UUID
    rule_name: str
    matched: bool
    condition_logic: ConditionLogic
    evaluated_conditions: list[dict[str, Any]]
    planned_actions: list[dict[str, Any]]
    blocked_reason: str | None = None


@dataclass
class EvaluationContext:
    """Instantánea segura de contexto para evaluar reglas sobre una conversación."""

    tenant: Tenant
    conversation: Conversation
    contact: Contact
    channel: str
    agent_id: uuid.UUID | None
    trigger_event: str
    event_key: str
    message_text: str = ""
    is_first_message: bool = False
    intent: str = "unknown"
    sentiment: str = "neutral"
    business_open: bool = True
    tag_ids: set[uuid.UUID] = field(default_factory=set)
    inactivity_minutes: int = 0
    depth: int = 0


@dataclass
class EngineOutcome:
    """Efectos resultantes de evaluar reglas en un turno de conversación."""

    reply_message_id: uuid.UUID | None = None
    suppress_ai_reply: bool = False
    handoff_triggered: bool = False
    knowledge_instruction: str | None = None
    executed_rule_ids: list[uuid.UUID] = field(default_factory=list)
    pending_execution_ids: list[uuid.UUID] = field(default_factory=list)


def require_manager(member: Member) -> None:
    if not can_edit_tenant(member.role):
        raise PermissionDeniedError("Solo dueño o administrador puede administrar reglas")


def catalog() -> dict[str, Any]:
    """Catálogo de disparadores, operadores y herramientas autorizadas para el editor visual."""
    return {
        "triggers": [
            {"id": "first_message", "label": "Primer mensaje del cliente"},
            {"id": "keyword", "label": "Palabras clave"},
            {"id": "intent", "label": "Intención detectada"},
            {"id": "sentiment", "label": "Sentimiento"},
            {"id": "tag", "label": "Etiquetas del cliente"},
            {"id": "channel", "label": "Canal de comunicación"},
            {"id": "business_hours", "label": "Horario del negocio"},
            {"id": "customer_data", "label": "Datos del cliente (CRM)"},
            {"id": "conversation_status", "label": "Estado de la conversación"},
            {"id": "inactivity", "label": "Tiempo de inactividad"},
        ],
        "tools": [{"id": tool_id, **meta} for tool_id, meta in AUTHORIZED_TOOLS.items()],
        "crm_fields": sorted(AUTHORIZED_CRM_FIELDS),
    }


async def _validate_rule_references(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    agent_id: uuid.UUID | None,
    conditions: list[dict[str, Any]],
    actions: list[dict[str, Any]],
) -> None:
    """Verifica que agentes, etiquetas y responsables referenciados pertenezcan al negocio."""
    if agent_id is not None:
        agent = await session.scalar(
            select(Agent.id).where(Agent.id == agent_id, Agent.tenant_id == tenant_id)
        )
        if agent is None:
            raise InvalidInputError("El agente seleccionado no pertenece a este negocio")

    tag_ids: set[uuid.UUID] = set()
    user_ids: set[uuid.UUID] = set()
    for cond in conditions:
        if cond.get("type") == "tag" and cond.get("value"):
            tag_ids.add(uuid.UUID(str(cond["value"])))
    for action in actions:
        tool = action.get("tool")
        args = action.get("args") or {}
        if tool in ("add_tag", "remove_tag") and args.get("tag_id"):
            tag_ids.add(uuid.UUID(str(args["tag_id"])))
        if tool == "assign_owner" and args.get("user_id"):
            user_ids.add(uuid.UUID(str(args["user_id"])))

    if tag_ids:
        known_tags = set(await session.scalars(select(CRMTag.id).where(CRMTag.id.in_(tag_ids))))
        if known_tags != tag_ids:
            raise InvalidInputError("Hay etiquetas en la regla que no pertenecen al negocio")

    if user_ids:
        known_users = set(
            await session.scalars(
                select(TenantMembership.user_id).where(
                    TenantMembership.tenant_id == tenant_id,
                    TenantMembership.user_id.in_(user_ids),
                )
            )
        )
        if known_users != user_ids:
            raise InvalidInputError("El responsable seleccionado no pertenece al negocio")


async def list_rules(session: AsyncSession) -> list[AutomationRule]:
    return list(
        await session.scalars(
            select(AutomationRule).order_by(
                AutomationRule.priority.asc(),
                AutomationRule.created_at.asc(),
                AutomationRule.id.asc(),
            )
        )
    )


async def get_rule(
    session: AsyncSession, rule_id: uuid.UUID, *, lock: bool = False
) -> AutomationRule:
    query = select(AutomationRule).where(AutomationRule.id == rule_id)
    row = await session.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise NotFoundError
    return row


async def create_rule(session: AsyncSession, member: Member, body: RuleInput) -> AutomationRule:
    require_manager(member)
    conditions = [c.model_dump() for c in body.conditions]
    actions = [a.model_dump() for a in body.actions]
    await _validate_rule_references(
        session, member.tenant_id, agent_id=body.agent_id, conditions=conditions, actions=actions
    )
    rule = AutomationRule(
        tenant_id=member.tenant_id,
        name=body.name,
        description=body.description,
        is_active=body.is_active,
        priority=body.priority,
        trigger_type=body.trigger_type,
        condition_logic=body.condition_logic,
        conditions=conditions,
        actions=actions,
        channels=list(body.channels),
        agent_id=body.agent_id,
        max_executions_per_conversation=body.max_executions_per_conversation,
        cooldown_seconds=body.cooldown_seconds,
        inactivity_minutes=body.inactivity_minutes,
        created_by=member.user_id,
        updated_by=member.user_id,
    )
    session.add(rule)
    try:
        await session.flush()
    except IntegrityError as exc:
        raise ConflictError("Ya existe una regla con ese nombre") from exc
    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="rules.create",
        entity_type="automation_rule",
        entity_id=rule.id,
        diff={"trigger_type": rule.trigger_type, "priority": rule.priority},
    )
    return rule


async def update_rule(
    session: AsyncSession, member: Member, rule_id: uuid.UUID, body: RulePatch
) -> AutomationRule:
    require_manager(member)
    rule = await get_rule(session, rule_id, lock=True)
    changes = body.model_dump(exclude_unset=True)
    if not changes:
        return rule

    next_trigger = changes.get("trigger_type", rule.trigger_type)
    next_inactivity = changes.get("inactivity_minutes", rule.inactivity_minutes)
    if next_trigger == "inactivity" and (next_inactivity is None or next_inactivity < 1):
        raise InvalidInputError("Las reglas de inactividad requieren inactivity_minutes (>= 1)")
    if next_trigger != "inactivity":
        changes["inactivity_minutes"] = None

    next_conditions = (
        [c.model_dump() for c in body.conditions]
        if body.conditions is not None
        else rule.conditions
    )
    next_actions = (
        [a.model_dump() for a in body.actions] if body.actions is not None else rule.actions
    )
    next_agent = changes.get("agent_id", rule.agent_id)
    await _validate_rule_references(
        session,
        member.tenant_id,
        agent_id=next_agent,
        conditions=next_conditions,
        actions=next_actions,
    )
    if "conditions" in changes:
        changes["conditions"] = next_conditions
    if "actions" in changes:
        changes["actions"] = next_actions

    for key, value in changes.items():
        setattr(rule, key, value)
    rule.updated_by = member.user_id
    try:
        await session.flush()
    except IntegrityError as exc:
        raise ConflictError("Ya existe una regla con ese nombre") from exc

    if changes.get("is_active") is False:
        await session.execute(
            update(RuleTimer)
            .where(RuleTimer.rule_id == rule.id, RuleTimer.status == "scheduled")
            .values(status="cancelled", cancel_reason="rule_disabled")
        )

    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="rules.update",
        entity_type="automation_rule",
        entity_id=rule.id,
        diff={"fields": sorted(changes.keys())},
    )
    return rule


async def delete_rule(session: AsyncSession, member: Member, rule_id: uuid.UUID) -> None:
    require_manager(member)
    rule = await get_rule(session, rule_id, lock=True)
    await session.delete(rule)
    await session.flush()
    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="rules.delete",
        entity_type="automation_rule",
        entity_id=rule_id,
    )


def evaluate_clause(clause: dict[str, Any], payload: dict[str, Any]) -> bool:
    """Evalúa de forma determinista una condición contra un diccionario de contexto."""
    ctype = clause.get("type")
    op = clause.get("operator", "equals")
    expected = clause.get("value")

    if ctype == "first_message":
        want = True if expected is None else bool(expected)
        return bool(payload.get("is_first_message")) is want

    if ctype == "keyword":
        text_val = str(payload.get("message_text") or "").lower()
        needle = str(expected or "").strip().lower()
        if not needle:
            return False
        if op == "not_contains":
            return needle not in text_val
        if op == "equals":
            return text_val.strip() == needle
        return needle in text_val

    if ctype == "intent":
        actual = str(payload.get("intent") or "unknown")
        return actual != str(expected) if op == "not_equals" else actual == str(expected)

    if ctype == "sentiment":
        actual = str(payload.get("sentiment") or "neutral")
        return actual != str(expected) if op == "not_equals" else actual == str(expected)

    if ctype == "tag":
        tags = {str(t) for t in payload.get("tag_ids", ())}
        target = str(expected or "")
        return target not in tags if op == "not_has" else target in tags

    if ctype == "channel":
        actual = str(payload.get("channel") or "")
        return actual != str(expected) if op == "not_equals" else actual == str(expected)

    if ctype == "business_hours":
        is_open = bool(payload.get("business_open", True))
        return is_open if expected == "open" else not is_open

    if ctype == "conversation_status":
        status = str(payload.get("conversation_status") or "open")
        mode = str(payload.get("conversation_mode") or "bot")
        target = str(expected or "")
        actual = mode if target in ("bot", "human") else status
        return actual != target if op == "not_equals" else actual == target

    if ctype == "inactivity":
        minutes = int(payload.get("inactivity_minutes") or 0)
        threshold = int(expected or 0)
        return minutes >= threshold

    if ctype == "customer_data":
        field_name = str(clause.get("field") or "")
        customer = payload.get("customer") or {}
        actual_val = customer.get(field_name)
        actual_str = "" if actual_val is None else str(actual_val).strip()
        if op == "is_empty":
            return actual_str == ""
        if op == "is_not_empty":
            return actual_str != ""
        exp_str = "" if expected is None else str(expected).strip()
        if op == "contains":
            return exp_str.lower() in actual_str.lower()
        if op == "not_contains":
            return exp_str.lower() not in actual_str.lower()
        if op == "not_equals":
            return actual_str.lower() != exp_str.lower()
        return actual_str.lower() == exp_str.lower()

    return False


def evaluate_rule_conditions(
    rule: AutomationRule, payload: dict[str, Any]
) -> tuple[bool, list[dict[str, Any]]]:
    """Evalúa todas las condiciones de la regla usando lógica Y (all) u O (any)."""
    clauses = list(rule.conditions or [])
    if not clauses:
        # Sin cláusulas extra: solo coincide si el disparador base coincide.
        if rule.trigger_type == "first_message":
            matched = bool(payload.get("is_first_message"))
            return matched, [{"type": "first_message", "matched": matched}]
        if rule.trigger_type == "inactivity":
            req = int(rule.inactivity_minutes or 0)
            matched = int(payload.get("inactivity_minutes") or 0) >= req
            return matched, [{"type": "inactivity", "threshold": req, "matched": matched}]
        return True, []

    results = [{**clause, "matched": evaluate_clause(clause, payload)} for clause in clauses]
    if rule.condition_logic == "any":
        return any(r["matched"] for r in results), results
    return all(r["matched"] for r in results), results


def simulate_rule(rule: AutomationRule, body: SimulationInput) -> SimulationResult:
    """Simula una regla sin producir efectos reales ni enviar mensajes."""
    if rule.channels and body.channel not in rule.channels:
        return SimulationResult(
            rule_id=rule.id,
            rule_name=rule.name,
            matched=False,
            condition_logic=rule.condition_logic,
            evaluated_conditions=[],
            planned_actions=[],
            blocked_reason=f"La regla no aplica al canal {body.channel}.",
        )
    payload = {
        "message_text": body.message_text,
        "is_first_message": body.is_first_message,
        "intent": body.intent,
        "sentiment": body.sentiment,
        "channel": body.channel,
        "business_open": body.business_open,
        "conversation_status": body.conversation_status,
        "conversation_mode": body.conversation_mode,
        "tag_ids": [str(t) for t in body.tag_ids],
        "customer": body.customer,
        "inactivity_minutes": body.inactivity_minutes,
    }
    matched, evaluated = evaluate_rule_conditions(rule, payload)
    planned = [
        {
            "tool": action["tool"],
            "label": AUTHORIZED_TOOLS.get(action["tool"], {}).get("label", action["tool"]),
            "args": action.get("args", {}),
            "requires_confirmation": bool(action.get("requires_confirmation", False)),
        }
        for action in (rule.actions if matched else [])
    ]
    return SimulationResult(
        rule_id=rule.id,
        rule_name=rule.name,
        matched=matched,
        condition_logic=rule.condition_logic,
        evaluated_conditions=evaluated,
        planned_actions=planned,
    )


def _contact_payload(contact: Contact) -> dict[str, Any]:
    return {
        "name": contact.crm_name or contact.display_name,
        "phone": contact.crm_phone or contact.phone_e164,
        "email": contact.email,
        "company": contact.company,
        "location": contact.location,
        "status": contact.sales_status,
        "owner_user_id": str(contact.owner_user_id) if contact.owner_user_id else None,
        **(contact.crm_values or {}),
    }


async def _execute_action(
    session: AsyncSession,
    *,
    tenant: Tenant,
    conversation: Conversation,
    contact: Contact,
    action: dict[str, Any],
    rule: AutomationRule,
    reply_already_decided: bool,
    bot_allowed: bool,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Ejecuta una única acción autorizada. Devuelve (resultado_auditable, efectos_turno)."""
    tool = action["tool"]
    args = action.get("args") or {}
    effects: dict[str, Any] = {}

    if tool not in AUTHORIZED_TOOLS:
        return {"tool": tool, "status": "rejected", "error": "Herramienta no autorizada"}, effects

    # Ninguna regla puede enviar mensajes si el contacto pidió baja o está bloqueado.
    if tool in ("send_predefined_reply", "ask_customer_info"):
        if reply_already_decided:
            return {"tool": tool, "status": "skipped", "reason": "reply_conflict_priority"}, effects
        if contact.blocked or contact.opted_out_at is not None or not bot_allowed:
            return {"tool": tool, "status": "skipped", "reason": "policy_blocked"}, effects
        if conversation.mode != ConversationMode.BOT:
            return {"tool": tool, "status": "skipped", "reason": "human_mode"}, effects
        text_body = args["text"] if tool == "send_predefined_reply" else args["prompt"]
        msg_id = await queue_text(session, conversation.id, text_body, sender_type=SenderType.BOT)
        effects["reply_message_id"] = msg_id
        effects["suppress_ai_reply"] = True
        return {"tool": tool, "status": "ok", "message_id": str(msg_id)}, effects

    if tool == "reply_with_knowledge":
        if reply_already_decided:
            return {"tool": tool, "status": "skipped", "reason": "reply_conflict_priority"}, effects
        effects["knowledge_instruction"] = args.get("instruction") or (
            "Responde usando exclusivamente el conocimiento autorizado del negocio."
        )
        return {"tool": tool, "status": "ok"}, effects

    if tool == "no_reply":
        if reply_already_decided:
            return {"tool": tool, "status": "skipped", "reason": "reply_conflict_priority"}, effects
        effects["suppress_ai_reply"] = True
        return {"tool": tool, "status": "ok", "reason": args.get("reason")}, effects

    if tool == "handoff_to_human":
        conversation.mode = ConversationMode.HUMAN
        conversation.needs_followup = True
        note = args.get("note") or f"Regla «{rule.name}» transfirió a asesor humano."
        session.add(
            HandoffEvent(
                tenant_id=tenant.id,
                conversation_id=conversation.id,
                from_mode=ConversationMode.BOT,
                to_mode=ConversationMode.HUMAN,
                reason=HandoffReason.AGENT_TOOL,
                note=note[:400],
            )
        )
        effects["handoff_triggered"] = True
        effects["suppress_ai_reply"] = True
        if args.get("message") and not reply_already_decided and not contact.opted_out_at:
            msg_id = await queue_text(
                session, conversation.id, args["message"], sender_type=SenderType.BOT
            )
            effects["reply_message_id"] = msg_id
        return {"tool": tool, "status": "ok"}, effects

    if tool == "pause_automation":
        conversation.mode = ConversationMode.PAUSED
        conversation.needs_followup = True
        effects["handoff_triggered"] = True
        effects["suppress_ai_reply"] = True
        return {"tool": tool, "status": "ok"}, effects

    if tool == "update_crm_field":
        patch = crm.AutomatedCustomerPatch.model_validate({args["field"]: args["value"]})
        await crm.apply_automated_update(
            session,
            tenant.id,
            contact.id,
            patch,
            source="rule",
            reason=f"Regla: {rule.name}",
            overwrite_existing=bool(args.get("overwrite_existing", False)),
        )
        return {"tool": tool, "status": "ok", "field": args["field"]}, effects

    if tool == "add_tag":
        tag_uuid = uuid.UUID(args["tag_id"])
        await crm.apply_automated_update(
            session,
            tenant.id,
            contact.id,
            crm.AutomatedCustomerPatch(add_tag_ids=[tag_uuid]),
            source="rule",
            reason=f"Regla: {rule.name}",
        )
        return {"tool": tool, "status": "ok", "tag_id": args["tag_id"]}, effects

    if tool == "remove_tag":
        tag_uuid = uuid.UUID(args["tag_id"])
        await crm.apply_automated_update(
            session,
            tenant.id,
            contact.id,
            crm.AutomatedCustomerPatch(remove_tag_ids=[tag_uuid]),
            source="rule",
            reason=f"Regla: {rule.name}",
        )
        return {"tool": tool, "status": "ok", "tag_id": args["tag_id"]}, effects

    if tool == "create_note":
        activity = await crm.add_automated_activity(
            session,
            tenant.id,
            contact.id,
            crm.ActivityInput(kind="note", body=args["body"]),
            source="rule",
            reason=f"Regla: {rule.name}",
        )
        return {"tool": tool, "status": "ok", "activity_id": str(activity.id)}, effects

    if tool == "create_task":
        due_date = date.today() + timedelta(days=int(args.get("due_days", 1)))
        activity = await crm.add_automated_activity(
            session,
            tenant.id,
            contact.id,
            crm.ActivityInput(kind="task", body=args["body"], due_on=due_date),
            source="rule",
            reason=f"Regla: {rule.name}",
        )
        return {"tool": tool, "status": "ok", "activity_id": str(activity.id)}, effects

    if tool == "assign_owner":
        owner_uuid = uuid.UUID(args["user_id"])
        await crm.apply_automated_update(
            session,
            tenant.id,
            contact.id,
            crm.AutomatedCustomerPatch(owner_user_id=owner_uuid),
            source="rule",
            reason=f"Regla: {rule.name}",
        )
        conversation.assigned_user_id = owner_uuid
        return {"tool": tool, "status": "ok", "user_id": args["user_id"]}, effects

    if tool == "create_or_update_opportunity":
        opp = await pipelines.upsert_automated_opportunity(
            session,
            tenant_id=tenant.id,
            pipeline_id=uuid.UUID(args["pipeline_id"]),
            stage_id=uuid.UUID(args["stage_id"]),
            contact_id=contact.id,
            conversation_id=conversation.id,
            title=args["title"],
            idempotency_key=f"rule:{rule.id}:conv:{conversation.id}",
            source="rule",
            reason=f"Regla: {rule.name}",
        )
        return {"tool": tool, "status": "ok", "opportunity_id": str(opp.id)}, effects

    if tool == "move_pipeline_stage":
        opp = await pipelines.move_automated_opportunity(
            session,
            tenant_id=tenant.id,
            contact_id=contact.id,
            stage_id=uuid.UUID(args["stage_id"]),
            source="rule",
            reason=f"Regla: {rule.name}",
        )
        return {
            "tool": tool,
            "status": "ok" if opp else "skipped",
            "opportunity_id": str(opp.id) if opp else None,
        }, effects

    return {"tool": tool, "status": "skipped"}, effects


async def evaluate_and_execute(session: AsyncSession, ctx: EvaluationContext) -> EngineOutcome:
    """Evalúa todas las reglas activas aplicables y ejecuta sus acciones con seguridad."""
    outcome = EngineOutcome()

    # Guardia contra recursividad y restricciones innegociables de seguridad/privacidad.
    if ctx.depth >= MAX_RULE_DEPTH:
        return outcome
    if not ctx.tenant.is_active or ctx.tenant.deleted_at is not None:
        return outcome
    if ctx.contact.is_group or ctx.contact.blocked or ctx.contact.opted_out_at is not None:
        return outcome

    rules = list(
        await session.scalars(
            select(AutomationRule)
            .where(AutomationRule.is_active.is_(True))
            .order_by(
                AutomationRule.priority.asc(),
                AutomationRule.created_at.asc(),
                AutomationRule.id.asc(),
            )
        )
    )
    if not rules:
        return outcome

    bot_allowed = await subscription.can_bot_answer(session, ctx.tenant)
    payload = {
        "message_text": ctx.message_text,
        "is_first_message": ctx.is_first_message,
        "intent": ctx.intent,
        "sentiment": ctx.sentiment,
        "channel": ctx.channel,
        "business_open": ctx.business_open,
        "conversation_status": ctx.conversation.status.value,
        "conversation_mode": ctx.conversation.mode.value,
        "tag_ids": [str(t) for t in ctx.tag_ids],
        "customer": _contact_payload(ctx.contact),
        "inactivity_minutes": ctx.inactivity_minutes,
    }
    now = datetime.now(UTC)

    for rule in rules:
        if rule.trigger_type == "inactivity" and ctx.trigger_event != "inactivity":
            continue
        if rule.trigger_type == "conversation_status" and ctx.trigger_event not in (
            "conversation_status",
            "inbound_message",
        ):
            continue
        if rule.channels and ctx.channel not in rule.channels:
            continue
        if rule.agent_id is not None and ctx.agent_id != rule.agent_id:
            continue

        matched, evaluated = evaluate_rule_conditions(rule, payload)
        if not matched:
            continue

        # Límites de ejecución por conversación y cooldown.
        prior_rows = list(
            await session.scalars(
                select(RuleExecution.created_at)
                .where(
                    RuleExecution.rule_id == rule.id,
                    RuleExecution.conversation_id == ctx.conversation.id,
                    RuleExecution.is_simulation.is_(False),
                    RuleExecution.status.in_(("executed", "approved", "pending_confirmation")),
                )
                .order_by(RuleExecution.created_at.desc())
            )
        )
        if len(prior_rows) >= rule.max_executions_per_conversation:
            continue
        if rule.cooldown_seconds > 0 and prior_rows:
            elapsed = (now - prior_rows[0]).total_seconds()
            if elapsed < rule.cooldown_seconds:
                continue

        # Idempotencia determinista: reserva la clave antes de ejecutar efectos secundarios.
        idempotency_key = f"{rule.id}:{ctx.conversation.id}:{ctx.event_key}"
        needs_confirmation = any(
            bool(action.get("requires_confirmation", False)) for action in (rule.actions or [])
        )
        initial_status = "pending_confirmation" if needs_confirmation else "executed"
        exec_id = await session.scalar(
            insert(RuleExecution)
            .values(
                tenant_id=ctx.tenant.id,
                rule_id=rule.id,
                conversation_id=ctx.conversation.id,
                contact_id=ctx.contact.id,
                trigger_event=ctx.trigger_event,
                idempotency_key=idempotency_key,
                status=initial_status,
                is_simulation=False,
                matched_conditions=evaluated,
                action_results=[],
            )
            .on_conflict_do_nothing(index_elements=["tenant_id", "idempotency_key"])
            .returning(RuleExecution.id)
        )
        if exec_id is None:
            # Ya se ejecutó para este mismo evento (idempotencia garantizada).
            continue

        execution = await session.get(RuleExecution, exec_id)
        if needs_confirmation:
            execution.action_results = [
                {"tool": a["tool"], "status": "pending_confirmation", "args": a.get("args", {})}
                for a in (rule.actions or [])
            ]
            outcome.pending_execution_ids.append(exec_id)
            continue

        results: list[dict[str, Any]] = []
        reply_decided = (
            outcome.reply_message_id is not None
            or outcome.suppress_ai_reply
            or outcome.handoff_triggered
        )
        try:
            for action in rule.actions or []:
                res, effects = await _execute_action(
                    session,
                    tenant=ctx.tenant,
                    conversation=ctx.conversation,
                    contact=ctx.contact,
                    action=action,
                    rule=rule,
                    reply_already_decided=reply_decided,
                    bot_allowed=bot_allowed,
                )
                results.append(res)
                if effects.get("reply_message_id") and outcome.reply_message_id is None:
                    outcome.reply_message_id = effects["reply_message_id"]
                if effects.get("suppress_ai_reply"):
                    outcome.suppress_ai_reply = True
                if effects.get("handoff_triggered"):
                    outcome.handoff_triggered = True
                if effects.get("knowledge_instruction") and outcome.knowledge_instruction is None:
                    outcome.knowledge_instruction = effects["knowledge_instruction"]
                if action["tool"] in REPLY_CONTROLLING_TOOLS and res.get("status") == "ok":
                    reply_decided = True
            execution.action_results = results
            outcome.executed_rule_ids.append(rule.id)
        except Exception as exc:  # noqa: BLE001 — registrar error sin romper el flujo
            logger.exception("Error ejecutando regla %s", rule.id)
            execution.status = "failed"
            execution.error = str(exc)[:400]
            execution.action_results = results

    await session.flush()
    return outcome


async def approve_execution(
    session: AsyncSession, member: Member, execution_id: uuid.UUID
) -> tuple[RuleExecution, uuid.UUID | None]:
    """Aprueba y ejecuta una ejecución pendiente de confirmación humana."""
    require_manager(member)
    execution = await session.scalar(
        select(RuleExecution).where(RuleExecution.id == execution_id).with_for_update()
    )
    if execution is None:
        raise NotFoundError
    if execution.status != "pending_confirmation":
        raise ConflictError("Esta ejecución ya no está pendiente de confirmación")

    rule = await get_rule(session, execution.rule_id)
    conversation = await session.get(Conversation, execution.conversation_id, with_for_update=True)
    contact = await session.get(Contact, execution.contact_id, with_for_update=True)
    tenant = await session.get(Tenant, member.tenant_id)
    if conversation is None or contact is None or tenant is None:
        raise NotFoundError

    bot_allowed = await subscription.can_bot_answer(session, tenant)
    results: list[dict[str, Any]] = []
    outbound_id: uuid.UUID | None = None
    reply_decided = False
    for action in rule.actions or []:
        res, effects = await _execute_action(
            session,
            tenant=tenant,
            conversation=conversation,
            contact=contact,
            action=action,
            rule=rule,
            reply_already_decided=reply_decided,
            bot_allowed=bot_allowed,
        )
        results.append(res)
        if effects.get("reply_message_id") and outbound_id is None:
            outbound_id = effects["reply_message_id"]
        if action["tool"] in REPLY_CONTROLLING_TOOLS and res.get("status") == "ok":
            reply_decided = True

    execution.status = "approved"
    execution.action_results = results
    execution.confirmed_by = member.user_id
    execution.confirmed_at = datetime.now(UTC)
    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="rules.execution.approve",
        entity_type="rule_execution",
        entity_id=execution.id,
        diff={"rule_id": str(rule.id)},
    )
    await session.flush()
    return execution, outbound_id


async def reject_execution(
    session: AsyncSession, member: Member, execution_id: uuid.UUID
) -> RuleExecution:
    require_manager(member)
    execution = await session.scalar(
        select(RuleExecution).where(RuleExecution.id == execution_id).with_for_update()
    )
    if execution is None:
        raise NotFoundError
    if execution.status != "pending_confirmation":
        raise ConflictError("Esta ejecución ya no está pendiente de confirmación")
    execution.status = "rejected"
    execution.confirmed_by = member.user_id
    execution.confirmed_at = datetime.now(UTC)
    audit.record(
        session,
        tenant_id=member.tenant_id,
        actor_user_id=member.user_id,
        action="rules.execution.reject",
        entity_type="rule_execution",
        entity_id=execution.id,
        diff={"rule_id": str(execution.rule_id)},
    )
    await session.flush()
    return execution


async def schedule_inactivity_timers(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    conversation: Conversation,
    *,
    channel: str,
) -> int:
    """Programa temporizadores persistentes para reglas de inactividad activas."""
    if conversation.status != ConversationStatus.OPEN:
        return 0
    rules = list(
        await session.scalars(
            select(AutomationRule).where(
                AutomationRule.is_active.is_(True),
                AutomationRule.trigger_type == "inactivity",
                AutomationRule.inactivity_minutes.is_not(None),
            )
        )
    )
    scheduled = 0
    now = datetime.now(UTC)
    for rule in rules:
        if rule.channels and channel not in rule.channels:
            continue
        due_at = now + timedelta(minutes=int(rule.inactivity_minutes or 1))
        await session.execute(
            update(RuleTimer)
            .where(
                RuleTimer.rule_id == rule.id,
                RuleTimer.conversation_id == conversation.id,
                RuleTimer.status == "scheduled",
            )
            .values(status="cancelled", cancel_reason="rescheduled")
        )
        session.add(
            RuleTimer(
                tenant_id=tenant_id,
                rule_id=rule.id,
                conversation_id=conversation.id,
                contact_id=conversation.contact_id,
                due_at=due_at,
                status="scheduled",
            )
        )
        scheduled += 1
    return scheduled


async def cancel_inactivity_timers(
    session: AsyncSession, conversation_id: uuid.UUID, reason: str
) -> int:
    """Cancela temporizadores de inactividad cuando cambian las condiciones."""
    result = await session.execute(
        update(RuleTimer)
        .where(
            RuleTimer.conversation_id == conversation_id,
            RuleTimer.status == "scheduled",
        )
        .values(status="cancelled", cancel_reason=reason[:120])
    )
    return int(result.rowcount or 0)


async def find_due_timers(
    *, factory: async_sessionmaker[AsyncSession] = SessionFactory, limit: int = 50
) -> list[tuple[uuid.UUID, uuid.UUID]]:
    """Lista temporizadores vencidos usando la función SECURITY DEFINER."""
    async with factory() as session:
        rows = (
            await session.execute(
                text("SELECT timer_id, tenant_id FROM due_rule_timers(:n)"), {"n": limit}
            )
        ).all()
    return [(row.timer_id, row.tenant_id) for row in rows]


async def fire_due_timer(
    timer_id: uuid.UUID,
    tenant_id: uuid.UUID,
    *,
    factory: async_sessionmaker[AsyncSession] = SessionFactory,
) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    """Dispara un temporizador vencido si las condiciones siguen vigentes.

    Devuelve (conversation_id, outbound_message_id) si se produjo algún efecto.
    """
    async with tenant_session(tenant_id, factory=factory) as session:
        timer = await session.scalar(
            select(RuleTimer)
            .where(RuleTimer.id == timer_id, RuleTimer.status == "scheduled")
            .with_for_update(skip_locked=True)
        )
        if timer is None:
            return None, None

        now = datetime.now(UTC)
        if timer.due_at > now:
            return None, None

        rule = await session.get(AutomationRule, timer.rule_id)
        conversation = await session.get(Conversation, timer.conversation_id, with_for_update=True)
        contact = await session.get(Contact, timer.contact_id)
        tenant = await session.get(Tenant, tenant_id)
        if (
            rule is None
            or not rule.is_active
            or conversation is None
            or contact is None
            or tenant is None
            or conversation.status != ConversationStatus.OPEN
            or contact.blocked
            or contact.opted_out_at is not None
        ):
            timer.status = "cancelled"
            timer.cancel_reason = "conditions_changed"
            return None, None

        instance = await session.get(ChannelInstance, conversation.channel_instance_id)
        channel = instance.channel.value if instance else "whatsapp"
        tag_ids = set(
            await session.scalars(
                select(CRMContactTag.tag_id).where(CRMContactTag.contact_id == contact.id)
            )
        )
        elapsed_min = int(
            (now - (conversation.last_message_at or conversation.created_at)).total_seconds() // 60
        )
        if elapsed_min < int(rule.inactivity_minutes or 1):
            timer.status = "cancelled"
            timer.cancel_reason = "recent_activity"
            return None, None

        intelligence = conversation.intelligence or {}
        ctx = EvaluationContext(
            tenant=tenant,
            conversation=conversation,
            contact=contact,
            channel=channel,
            agent_id=None,
            trigger_event="inactivity",
            event_key=f"timer:{timer.id}",
            intent=str(intelligence.get("intent") or "unknown"),
            sentiment=str(intelligence.get("sentiment") or "neutral"),
            business_open=hours.is_open(tenant.business_hours, tenant.timezone, now),
            tag_ids=tag_ids,
            inactivity_minutes=elapsed_min,
        )
        outcome = await evaluate_and_execute(session, ctx)
        timer.status = "fired"
        timer.fired_at = now
        return conversation.id, outcome.reply_message_id


async def build_inbound_context(
    session: AsyncSession,
    *,
    tenant: Tenant,
    conversation: Conversation,
    contact: Contact,
    channel: str,
    agent_id: uuid.UUID | None,
    fresh: list[Message],
    business_open: bool,
) -> EvaluationContext:
    """Construye el contexto de evaluación para mensajes entrantes en bot_reply."""
    inbound_count = await session.scalar(
        select(func.count())
        .select_from(Message)
        .where(
            and_(
                Message.conversation_id == conversation.id,
                Message.direction == MessageDirection.INBOUND,
            )
        )
    )
    tag_ids = set(
        await session.scalars(
            select(CRMContactTag.tag_id).where(CRMContactTag.contact_id == contact.id)
        )
    )
    intelligence = conversation.intelligence or {}
    combined_text = "\n".join(
        (m.text or m.transcript or "").strip() for m in fresh if (m.text or m.transcript)
    )
    return EvaluationContext(
        tenant=tenant,
        conversation=conversation,
        contact=contact,
        channel=channel,
        agent_id=agent_id,
        trigger_event="inbound_message",
        event_key=f"msg:{fresh[-1].id}",
        message_text=combined_text,
        is_first_message=(int(inbound_count or 0) <= len(fresh)),
        intent=str(intelligence.get("intent") or "unknown"),
        sentiment=str(intelligence.get("sentiment") or "neutral"),
        business_open=business_open,
        tag_ids=tag_ids,
    )
