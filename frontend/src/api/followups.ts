import { api, query } from "./client";

export type FollowupTriggerType = "conversation_no_reply" | "opportunity_inactive";
export type FollowupStatus =
  | "pending_review"
  | "scheduled"
  | "sending"
  | "sent"
  | "cancelled"
  | "failed";
export type FollowupChannel = "whatsapp" | "instagram";

export interface FollowupRule {
  id: string;
  name: string;
  description: string | null;
  is_active: boolean;
  trigger_type: FollowupTriggerType;
  pipeline_id: string | null;
  pipeline_name: string | null;
  stage_id: string | null;
  stage_name: string | null;
  channels: FollowupChannel[];
  delay_minutes: number;
  respect_business_hours: boolean;
  schedule_window_start: string | null;
  schedule_window_end: string | null;
  message_template: string;
  requires_review: boolean;
  max_per_target: number;
  cooldown_hours: number;
  max_attempts: number;
  pending_count: number;
  sent_count: number;
  created_at: string;
  updated_at: string;
}

export interface FollowupRuleInput {
  name: string;
  description?: string | null;
  is_active?: boolean;
  trigger_type: FollowupTriggerType;
  pipeline_id?: string | null;
  stage_id?: string | null;
  channels?: FollowupChannel[];
  delay_minutes: number;
  respect_business_hours?: boolean;
  schedule_window_start?: string | null;
  schedule_window_end?: string | null;
  message_template: string;
  requires_review?: boolean;
  max_per_target?: number;
  cooldown_hours?: number;
  max_attempts?: number;
}

export interface FollowupJob {
  id: string;
  rule_id: string;
  rule_name: string;
  contact_id: string;
  contact_name: string;
  conversation_id: string | null;
  opportunity_id: string | null;
  opportunity_title: string | null;
  outbound_message_id: string | null;
  channel: FollowupChannel;
  trigger_type: FollowupTriggerType;
  step_number: number;
  status: FollowupStatus;
  rendered_body: string;
  scheduled_for: string;
  attempts: number;
  max_attempts: number;
  last_error: string | null;
  cancel_reason: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  sent_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface FollowupCounts {
  pending_review: number;
  scheduled: number;
  sending: number;
  sent: number;
  cancelled: number;
  failed: number;
  active_rules: number;
  total_rules: number;
}

export interface PauseAllResult {
  rules_paused: number;
  jobs_cancelled: number;
}

export const TRIGGER_LABELS: Record<FollowupTriggerType, string> = {
  conversation_no_reply: "Conversación sin respuesta",
  opportunity_inactive: "Oportunidad sin actividad",
};

export const STATUS_LABELS: Record<FollowupStatus, string> = {
  pending_review: "Por revisar",
  scheduled: "Programado",
  sending: "Enviando",
  sent: "Enviado",
  cancelled: "Cancelado",
  failed: "Fallido",
};

export const CANCEL_REASON_LABELS: Record<string, string> = {
  customer_replied: "El cliente respondió",
  contact_opted_out: "El cliente pidió no ser contactado",
  contact_blocked: "Contacto bloqueado",
  contact_ineligible: "Contacto no elegible",
  human_taken: "Un asesor tomó la conversación",
  conversation_closed: "Conversación cerrada",
  opportunity_changed: "La oportunidad cambió de etapa",
  opportunity_closed: "La oportunidad se cerró",
  rule_disabled: "Regla pausada o desactivada",
  rule_deleted: "Regla eliminada",
  paused_by_user: "Pausado por el equipo",
  cancelled_by_user: "Cancelado por el equipo",
  ig_window_expired: "Fuera de la ventana de 24 h de Instagram",
  channel_disconnected: "Canal desconectado",
  subscription_inactive: "Suscripción inactiva o sin cuota",
};

export const followupsApi = {
  counts: () => api<FollowupCounts>("/followups/counts"),
  listRules: () => api<FollowupRule[]>("/followups/rules"),
  createRule: (body: FollowupRuleInput) =>
    api<FollowupRule>("/followups/rules", { method: "POST", body }),
  updateRule: (id: string, body: Partial<FollowupRuleInput>) =>
    api<FollowupRule>(`/followups/rules/${id}`, { method: "PATCH", body }),
  deleteRule: (id: string) => api<void>(`/followups/rules/${id}`, { method: "DELETE" }),
  pauseAll: () => api<PauseAllResult>("/followups/pause-all", { method: "POST", body: {} }),
  listJobs: (params?: {
    status?: FollowupStatus | "";
    rule_id?: string;
    channel?: FollowupChannel | "";
    contact_id?: string;
    conversation_id?: string;
    opportunity_id?: string;
    limit?: number;
  }) =>
    api<FollowupJob[]>(
      "/followups" +
        query({
          status: params?.status || undefined,
          rule_id: params?.rule_id || undefined,
          channel: params?.channel || undefined,
          contact_id: params?.contact_id || undefined,
          conversation_id: params?.conversation_id || undefined,
          opportunity_id: params?.opportunity_id || undefined,
          limit: params?.limit,
        }),
    ),
  approveJob: (id: string, body: { message?: string; scheduled_for?: string }) =>
    api<FollowupJob>(`/followups/${id}/approve`, { method: "POST", body }),
  cancelJob: (id: string, reason?: string) =>
    api<FollowupJob>(`/followups/${id}/cancel`, {
      method: "POST",
      body: reason ? { reason } : {},
    }),
};
