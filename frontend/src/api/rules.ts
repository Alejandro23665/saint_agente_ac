import { api, query } from "./client";

export type TriggerType =
  | "first_message"
  | "keyword"
  | "intent"
  | "sentiment"
  | "tag"
  | "channel"
  | "business_hours"
  | "customer_data"
  | "conversation_status"
  | "inactivity";

export type ConditionLogic = "all" | "any";
export type ConditionOperator =
  | "equals"
  | "not_equals"
  | "contains"
  | "not_contains"
  | "has"
  | "not_has"
  | "is_empty"
  | "is_not_empty";

export type ToolName =
  | "send_predefined_reply"
  | "reply_with_knowledge"
  | "ask_customer_info"
  | "update_crm_field"
  | "add_tag"
  | "remove_tag"
  | "create_note"
  | "create_task"
  | "assign_owner"
  | "handoff_to_human"
  | "pause_automation"
  | "no_reply"
  | "create_or_update_opportunity"
  | "move_pipeline_stage";

export interface ConditionClause {
  type: TriggerType;
  operator: ConditionOperator;
  value?: string | number | boolean | null;
  field?: string | null;
}

export interface ActionSpec {
  tool: ToolName;
  args: Record<string, unknown>;
  requires_confirmation?: boolean;
}

export interface AutomationRule {
  id: string;
  name: string;
  description: string | null;
  is_active: boolean;
  priority: number;
  trigger_type: TriggerType;
  condition_logic: ConditionLogic;
  conditions: ConditionClause[];
  actions: ActionSpec[];
  channels: ("whatsapp" | "instagram")[];
  agent_id: string | null;
  max_executions_per_conversation: number;
  cooldown_seconds: number;
  inactivity_minutes: number | null;
  created_by: string | null;
  updated_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface RuleInput {
  name: string;
  description?: string | null;
  is_active: boolean;
  priority: number;
  trigger_type: TriggerType;
  condition_logic: ConditionLogic;
  conditions: ConditionClause[];
  actions: ActionSpec[];
  channels: ("whatsapp" | "instagram")[];
  agent_id?: string | null;
  max_executions_per_conversation: number;
  cooldown_seconds: number;
  inactivity_minutes?: number | null;
}

export interface RuleExecution {
  id: string;
  rule_id: string;
  conversation_id: string | null;
  contact_id: string | null;
  trigger_event: string;
  status: "executed" | "pending_confirmation" | "approved" | "rejected" | "skipped" | "failed";
  is_simulation: boolean;
  matched_conditions: Record<string, unknown>[];
  action_results: Record<string, unknown>[];
  error: string | null;
  executed_by: string | null;
  confirmed_by: string | null;
  confirmed_at: string | null;
  created_at: string;
}

export interface SimulationInput {
  message_text: string;
  is_first_message: boolean;
  intent: string;
  sentiment: "positive" | "neutral" | "negative";
  channel: "whatsapp" | "instagram";
  business_open: boolean;
  conversation_status: "open" | "closed";
  conversation_mode: "bot" | "human";
  tag_ids: string[];
  customer: Record<string, unknown>;
  inactivity_minutes: number;
}

export interface SimulationResult {
  rule_id: string;
  rule_name: string;
  matched: boolean;
  condition_logic: ConditionLogic;
  evaluated_conditions: Record<string, unknown>[];
  planned_actions: {
    tool: ToolName;
    label: string;
    args: Record<string, unknown>;
    requires_confirmation: boolean;
  }[];
  blocked_reason: string | null;
}

export const TRIGGER_LABELS: Record<TriggerType, string> = {
  first_message: "Primer mensaje del cliente",
  keyword: "Palabras clave",
  intent: "Intención detectada",
  sentiment: "Sentimiento",
  tag: "Etiquetas del cliente",
  channel: "Canal de comunicación",
  business_hours: "Horario del negocio",
  customer_data: "Datos del cliente (CRM)",
  conversation_status: "Estado de conversación",
  inactivity: "Tiempo de inactividad",
};

export const TOOL_LABELS: Record<ToolName, string> = {
  send_predefined_reply: "Enviar respuesta predefinida",
  reply_with_knowledge: "Responder con conocimiento autorizado",
  ask_customer_info: "Solicitar información al cliente",
  update_crm_field: "Actualizar campo del CRM",
  add_tag: "Agregar etiqueta",
  remove_tag: "Eliminar etiqueta",
  create_note: "Crear nota interna",
  create_task: "Crear tarea con vencimiento",
  assign_owner: "Asignar responsable",
  handoff_to_human: "Transferir a asesor humano",
  pause_automation: "Pausar atención automática",
  no_reply: "No responder",
  create_or_update_opportunity: "Crear oportunidad en embudo",
  move_pipeline_stage: "Mover oportunidad a etapa",
};

export const INTENT_OPTIONS: Record<string, string> = {
  general: "Consulta general",
  price: "Solicitud de precio",
  purchase: "Interés de compra",
  product: "Información sobre productos",
  objection: "Objeción comercial",
  negotiation: "Negociación",
  payment: "Consulta sobre pagos",
  support: "Solicitud de soporte",
  complaint: "Reclamo",
  human: "Solicitud de asesor humano",
  opt_out: "Petición de baja",
  unknown: "Intención desconocida",
};

export const rulesApi = {
  intentOptions: () => api<Record<string, string>>("/rules/intent-options"),
  list: () => api<AutomationRule[]>("/rules"),
  get: (id: string) => api<AutomationRule>(`/rules/${id}`),
  create: (body: RuleInput) => api<AutomationRule>("/rules", { method: "POST", body }),
  update: (id: string, body: Partial<RuleInput>) =>
    api<AutomationRule>(`/rules/${id}`, { method: "PATCH", body }),
  remove: (id: string) => api<void>(`/rules/${id}`, { method: "DELETE" }),
  simulate: (id: string, body: SimulationInput) =>
    api<SimulationResult>(`/rules/${id}/simulate`, { method: "POST", body }),
  executions: (filters: { rule_id?: string; status?: string } = {}) =>
    api<RuleExecution[]>(`/rules/executions${query({ ...filters })}`),
  approveExecution: (id: string) =>
    api<RuleExecution>(`/rules/executions/${id}/approve`, { method: "POST" }),
  rejectExecution: (id: string) =>
    api<RuleExecution>(`/rules/executions/${id}/reject`, { method: "POST" }),
};
