import { useState } from "react";

import { crmApi } from "../api/crm";
import {
  INTENT_OPTIONS,
  rulesApi,
  TOOL_LABELS,
  TRIGGER_LABELS,
} from "../api/rules";
import type {
  ActionSpec,
  AutomationRule,
  ConditionClause,
  ConditionLogic,
  ConditionOperator,
  RuleInput,
  ToolName,
  TriggerType,
} from "../api/rules";
import { useDashboard } from "../layout/dashboard";
import { errorText, useResource } from "../lib/useResource";
import { Alert } from "./Alert";
import { Button } from "./Button";
import { Spinner } from "./Feedback";
import { SelectField, TextField } from "./Field";

function defaultCondition(type: TriggerType): ConditionClause {
  if (type === "intent") return { type, operator: "equals", value: "price" };
  if (type === "sentiment") return { type, operator: "equals", value: "negative" };
  if (type === "channel") return { type, operator: "equals", value: "whatsapp" };
  if (type === "business_hours") return { type, operator: "equals", value: "closed" };
  if (type === "first_message") return { type, operator: "equals", value: true };
  if (type === "customer_data") return { type, field: "status", operator: "equals", value: "lead" };
  if (type === "conversation_status") return { type, operator: "equals", value: "open" };
  if (type === "keyword") return { type, operator: "contains", value: "" };
  if (type === "inactivity") return { type, operator: "equals", value: 30 };
  return { type, operator: "has", value: "" };
}

function defaultAction(tool: ToolName, firstTagId?: string, firstMemberId?: string): ActionSpec {
  if (tool === "send_predefined_reply") return { tool, args: { text: "" }, requires_confirmation: false };
  if (tool === "reply_with_knowledge") return { tool, args: { instruction: "" }, requires_confirmation: false };
  if (tool === "ask_customer_info") return { tool, args: { prompt: "" }, requires_confirmation: false };
  if (tool === "update_crm_field") return { tool, args: { field: "status", value: "lead", overwrite_existing: false }, requires_confirmation: false };
  if (tool === "add_tag" || tool === "remove_tag") return { tool, args: { tag_id: firstTagId ?? "" }, requires_confirmation: false };
  if (tool === "create_note") return { tool, args: { body: "" }, requires_confirmation: false };
  if (tool === "create_task") return { tool, args: { body: "", due_days: 1 }, requires_confirmation: false };
  if (tool === "assign_owner") return { tool, args: { user_id: firstMemberId ?? "" }, requires_confirmation: false };
  if (tool === "handoff_to_human") return { tool, args: { note: "" }, requires_confirmation: false };
  if (tool === "pause_automation") return { tool, args: { note: "" }, requires_confirmation: false };
  return { tool: "no_reply", args: { reason: "" }, requires_confirmation: false };
}

export function RuleEditor({
  rule,
  saved,
  cancel,
}: {
  rule?: AutomationRule;
  saved: (value: AutomationRule) => void;
  cancel: () => void;
}) {
  const { members } = useDashboard();
  const tags = useResource(crmApi.tags);
  const customIntents = useResource(rulesApi.intentOptions);
  const intentOptions = { ...INTENT_OPTIONS, ...customIntents.data };
  const [name, setName] = useState(rule?.name ?? "");
  const [description, setDescription] = useState(rule?.description ?? "");
  const [isActive, setIsActive] = useState(rule?.is_active ?? true);
  const [priority, setPriority] = useState(rule?.priority ?? 100);
  const [triggerType, setTriggerType] = useState<TriggerType>(rule?.trigger_type ?? "intent");
  const [logic, setLogic] = useState<ConditionLogic>(rule?.condition_logic ?? "all");
  const [conditions, setConditions] = useState<ConditionClause[]>(
    rule?.conditions.length ? rule.conditions : [defaultCondition("intent")],
  );
  const [actions, setActions] = useState<ActionSpec[]>(
    rule?.actions.length ? rule.actions : [defaultAction("create_task")],
  );
  const [channels, setChannels] = useState<("whatsapp" | "instagram")[]>(rule?.channels ?? []);
  const [maxExec, setMaxExec] = useState(rule?.max_executions_per_conversation ?? 1);
  const [cooldown, setCooldown] = useState(rule?.cooldown_seconds ?? 0);
  const [inactivityMinutes, setInactivityMinutes] = useState(rule?.inactivity_minutes ?? 30);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function toggleChannel(channel: "whatsapp" | "instagram") {
    setChannels((prev) =>
      prev.includes(channel) ? prev.filter((item) => item !== channel) : [...prev, channel],
    );
  }

  function updateCondition(index: number, patch: Partial<ConditionClause>) {
    setConditions((prev) => prev.map((item, i) => (i === index ? { ...item, ...patch } : item)));
  }

  function updateAction(index: number, next: ActionSpec) {
    setActions((prev) => prev.map((item, i) => (i === index ? next : item)));
  }

  async function submit() {
    if (!name.trim()) return;
    setSaving(true);
    setError(null);
    const body: RuleInput = {
      name: name.trim(),
      description: description.trim() || null,
      is_active: isActive,
      priority: Number(priority) || 100,
      trigger_type: triggerType,
      condition_logic: logic,
      conditions,
      actions,
      channels,
      max_executions_per_conversation: Number(maxExec) || 1,
      cooldown_seconds: Number(cooldown) || 0,
      inactivity_minutes: triggerType === "inactivity" ? Number(inactivityMinutes) || 30 : null,
    };
    try {
      saved(rule ? await rulesApi.update(rule.id, body) : await rulesApi.create(body));
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setSaving(false);
    }
  }

  if (tags.loading) return <Spinner label="Cargando configuración de reglas" />;
  const tagList = tags.data ?? [];
  const memberList = members ?? [];

  return (
    <form
      className="rules-form"
      onSubmit={(event) => {
        event.preventDefault();
        void submit();
      }}
    >
      {error && <Alert kind="error" title="No pudimos guardar la regla">{error}</Alert>}

      <fieldset disabled={saving} className="rules-grid">
        <legend>Identificación y límites</legend>
        <TextField
          label="Nombre de la regla"
          value={name}
          required
          maxLength={120}
          placeholder="Ej. Etiquetar consulta de precios"
          onChange={(e) => setName(e.target.value)}
        />
        <TextField
          label="Descripción"
          value={description}
          maxLength={500}
          placeholder="Qué automatiza esta regla"
          onChange={(e) => setDescription(e.target.value)}
        />
        <SelectField
          label="Disparador principal"
          value={triggerType}
          onChange={(e) => setTriggerType(e.target.value as TriggerType)}
        >
          {(Object.entries(TRIGGER_LABELS) as [TriggerType, string][]).map(([key, label]) => (
            <option key={key} value={key}>{label}</option>
          ))}
        </SelectField>
        <TextField
          label="Prioridad (menor = primero)"
          type="number"
          min={1}
          max={10000}
          value={String(priority)}
          onChange={(e) => setPriority(Number(e.target.value))}
        />
        <TextField
          label="Máx. ejecuciones por chat"
          type="number"
          min={1}
          max={100}
          value={String(maxExec)}
          onChange={(e) => setMaxExec(Number(e.target.value))}
        />
        <TextField
          label="Espera entre ejecuciones (seg)"
          type="number"
          min={0}
          max={86400}
          value={String(cooldown)}
          onChange={(e) => setCooldown(Number(e.target.value))}
        />
        {triggerType === "inactivity" && (
          <TextField
            label="Minutos de inactividad"
            type="number"
            min={1}
            max={43200}
            value={String(inactivityMinutes)}
            onChange={(e) => setInactivityMinutes(Number(e.target.value))}
          />
        )}
        <div className="rules-checks">
          <label className="check">
            <input type="checkbox" checked={isActive} onChange={(e) => setIsActive(e.target.checked)} />
            Regla activa
          </label>
          <label className="check">
            <input type="checkbox" checked={channels.includes("whatsapp")} onChange={() => toggleChannel("whatsapp")} />
            Solo WhatsApp
          </label>
          <label className="check">
            <input type="checkbox" checked={channels.includes("instagram")} onChange={() => toggleChannel("instagram")} />
            Solo Instagram
          </label>
        </div>
      </fieldset>

      <fieldset disabled={saving} className="rules-block">
        <legend>CUANDO ocurre...</legend>
        <div className="rules-logic-row">
          <SelectField
            label="Combinación de condiciones"
            value={logic}
            onChange={(e) => setLogic(e.target.value as ConditionLogic)}
          >
            <option value="all">Todas deben cumplirse (Y)</option>
            <option value="any">Basta con que una se cumpla (O)</option>
          </SelectField>
          <Button
            type="button"
            small
            variant="secondary"
            onClick={() => setConditions((prev) => [...prev, defaultCondition("keyword")])}
          >
            + Condición
          </Button>
        </div>

        <ul className="rules-clause-list">
          {conditions.map((clause, index) => (
            <li key={index} className="rules-clause-row">
              <SelectField
                label="Condición"
                value={clause.type}
                onChange={(e) => updateCondition(index, defaultCondition(e.target.value as TriggerType))}
              >
                {(Object.entries(TRIGGER_LABELS) as [TriggerType, string][]).map(([key, label]) => (
                  <option key={key} value={key}>{label}</option>
                ))}
              </SelectField>

              {clause.type === "customer_data" && (
                <SelectField
                  label="Campo CRM"
                  value={clause.field ?? "status"}
                  onChange={(e) => updateCondition(index, { field: e.target.value })}
                >
                  <option value="status">Estado comercial</option>
                  <option value="company">Empresa</option>
                  <option value="email">Correo</option>
                  <option value="location">Ubicación</option>
                  <option value="phone">Teléfono</option>
                </SelectField>
              )}

              <SelectField
                label="Operador"
                value={clause.operator}
                onChange={(e) => updateCondition(index, { operator: e.target.value as ConditionOperator })}
              >
                <option value="equals">Es igual a</option>
                <option value="not_equals">No es igual a</option>
                <option value="contains">Contiene</option>
                <option value="not_contains">No contiene</option>
                <option value="has">Tiene etiqueta</option>
                <option value="not_has">No tiene etiqueta</option>
                <option value="is_empty">Está vacío</option>
                <option value="is_not_empty">No está vacío</option>
              </SelectField>

              {clause.type === "intent" ? (
                <SelectField
                  label="Valor"
                  value={String(clause.value ?? "price")}
                  onChange={(e) => updateCondition(index, { value: e.target.value })}
                >
                  {typeof clause.value === "string" && !Object.hasOwn(intentOptions, clause.value) && (
                    <option value={clause.value}>Motivo no disponible</option>
                  )}
                  {Object.entries(intentOptions).map(([key, label]) => (
                    <option key={key} value={key}>{label}</option>
                  ))}
                </SelectField>
              ) : clause.type === "sentiment" ? (
                <SelectField
                  label="Valor"
                  value={String(clause.value ?? "negative")}
                  onChange={(e) => updateCondition(index, { value: e.target.value })}
                >
                  <option value="positive">Positivo</option>
                  <option value="neutral">Neutral</option>
                  <option value="negative">Negativo</option>
                </SelectField>
              ) : clause.type === "channel" ? (
                <SelectField
                  label="Valor"
                  value={String(clause.value ?? "whatsapp")}
                  onChange={(e) => updateCondition(index, { value: e.target.value })}
                >
                  <option value="whatsapp">WhatsApp</option>
                  <option value="instagram">Instagram</option>
                </SelectField>
              ) : clause.type === "business_hours" ? (
                <SelectField
                  label="Valor"
                  value={String(clause.value ?? "closed")}
                  onChange={(e) => updateCondition(index, { value: e.target.value })}
                >
                  <option value="open">Dentro de horario</option>
                  <option value="closed">Fuera de horario</option>
                </SelectField>
              ) : clause.type === "tag" ? (
                <SelectField
                  label="Etiqueta"
                  value={String(clause.value ?? "")}
                  onChange={(e) => updateCondition(index, { value: e.target.value })}
                >
                  <option value="">Selecciona una etiqueta</option>
                  {tagList.map((tag) => (
                    <option key={tag.id} value={tag.id}>{tag.name}</option>
                  ))}
                </SelectField>
              ) : clause.operator !== "is_empty" && clause.operator !== "is_not_empty" && clause.type !== "first_message" ? (
                <TextField
                  label="Valor"
                  value={String(clause.value ?? "")}
                  onChange={(e) => updateCondition(index, { value: e.target.value })}
                />
              ) : null}

              <Button
                type="button"
                small
                variant="ghost"
                onClick={() => setConditions((prev) => prev.filter((_, i) => i !== index))}
              >
                Quitar
              </Button>
            </li>
          ))}
        </ul>
      </fieldset>

      <fieldset disabled={saving} className="rules-block">
        <legend>ENTONCES ejecutar...</legend>
        <Button
          type="button"
          small
          variant="secondary"
          onClick={() =>
            setActions((prev) => [
              ...prev,
              defaultAction("create_note", tagList[0]?.id, memberList[0]?.user_id),
            ])
          }
        >
          + Acción
        </Button>

        <ul className="rules-clause-list">
          {actions.map((action, index) => (
            <li key={index} className="rules-clause-row">
              <SelectField
                label="Acción"
                value={action.tool}
                onChange={(e) =>
                  updateAction(
                    index,
                    defaultAction(e.target.value as ToolName, tagList[0]?.id, memberList[0]?.user_id),
                  )
                }
              >
                {(Object.entries(TOOL_LABELS) as [ToolName, string][]).map(([key, label]) => (
                  <option key={key} value={key}>{label}</option>
                ))}
              </SelectField>

              {(action.tool === "add_tag" || action.tool === "remove_tag") && (
                <SelectField
                  label="Etiqueta"
                  value={String(action.args.tag_id ?? "")}
                  onChange={(e) => updateAction(index, { ...action, args: { tag_id: e.target.value } })}
                >
                  <option value="">Selecciona una etiqueta</option>
                  {tagList.map((tag) => (
                    <option key={tag.id} value={tag.id}>{tag.name}</option>
                  ))}
                </SelectField>
              )}

              {action.tool === "assign_owner" && (
                <SelectField
                  label="Responsable"
                  value={String(action.args.user_id ?? "")}
                  onChange={(e) => updateAction(index, { ...action, args: { user_id: e.target.value } })}
                >
                  <option value="">Selecciona un miembro</option>
                  {memberList.map((member) => (
                    <option key={member.user_id} value={member.user_id}>{member.full_name}</option>
                  ))}
                </SelectField>
              )}

              {action.tool === "send_predefined_reply" && (
                <TextField
                  label="Mensaje a enviar"
                  value={String(action.args.text ?? "")}
                  required
                  onChange={(e) => updateAction(index, { ...action, args: { text: e.target.value } })}
                />
              )}

              {action.tool === "ask_customer_info" && (
                <TextField
                  label="Pregunta al cliente"
                  value={String(action.args.prompt ?? "")}
                  required
                  onChange={(e) => updateAction(index, { ...action, args: { prompt: e.target.value } })}
                />
              )}

              {action.tool === "create_note" && (
                <TextField
                  label="Texto de la nota"
                  value={String(action.args.body ?? "")}
                  required
                  onChange={(e) => updateAction(index, { ...action, args: { body: e.target.value } })}
                />
              )}

              {action.tool === "create_task" && (
                <>
                  <TextField
                    label="Descripción de la tarea"
                    value={String(action.args.body ?? "")}
                    required
                    onChange={(e) =>
                      updateAction(index, { ...action, args: { ...action.args, body: e.target.value } })
                    }
                  />
                  <TextField
                    label="Vence en (días)"
                    type="number"
                    min={0}
                    max={365}
                    value={String(action.args.due_days ?? 1)}
                    onChange={(e) =>
                      updateAction(index, {
                        ...action,
                        args: { ...action.args, due_days: Number(e.target.value) },
                      })
                    }
                  />
                </>
              )}

              {action.tool === "update_crm_field" && (
                <>
                  <SelectField
                    label="Campo"
                    value={String(action.args.field ?? "status")}
                    onChange={(e) =>
                      updateAction(index, { ...action, args: { ...action.args, field: e.target.value } })
                    }
                  >
                    <option value="status">Estado comercial</option>
                    <option value="company">Empresa</option>
                    <option value="location">Ubicación</option>
                    <option value="email">Correo</option>
                  </SelectField>
                  <TextField
                    label="Valor"
                    value={String(action.args.value ?? "")}
                    required
                    onChange={(e) =>
                      updateAction(index, { ...action, args: { ...action.args, value: e.target.value } })
                    }
                  />
                </>
              )}

              {(action.tool === "handoff_to_human" || action.tool === "pause_automation") && (
                <TextField
                  label="Motivo interno"
                  value={String(action.args.note ?? "")}
                  onChange={(e) => updateAction(index, { ...action, args: { ...action.args, note: e.target.value } })}
                />
              )}

              {action.tool === "no_reply" && (
                <TextField
                  label="Motivo"
                  value={String(action.args.reason ?? "")}
                  onChange={(e) => updateAction(index, { ...action, args: { reason: e.target.value } })}
                />
              )}

              {action.tool === "reply_with_knowledge" && (
                <TextField
                  label="Guía adicional (opcional)"
                  value={String(action.args.instruction ?? "")}
                  onChange={(e) => updateAction(index, { ...action, args: { instruction: e.target.value } })}
                />
              )}

              <label className="check">
                <input
                  type="checkbox"
                  checked={Boolean(action.requires_confirmation)}
                  onChange={(e) =>
                    updateAction(index, { ...action, requires_confirmation: e.target.checked })
                  }
                />
                Pedir confirmación humana
              </label>

              {actions.length > 1 && (
                <Button
                  type="button"
                  small
                  variant="ghost"
                  onClick={() => setActions((prev) => prev.filter((_, i) => i !== index))}
                >
                  Quitar
                </Button>
              )}
            </li>
          ))}
        </ul>
      </fieldset>

      <div className="rules-actions-bar">
        <Button type="button" variant="secondary" onClick={cancel} disabled={saving}>Cancelar</Button>
        <Button type="submit" busy={saving}>{rule ? "Guardar cambios" : "Crear regla"}</Button>
      </div>
    </form>
  );
}
