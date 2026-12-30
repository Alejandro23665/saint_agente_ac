import { api, query } from "./client";

export type TemplateCategory = "marketing" | "utility" | "authentication";
export type TemplateMetaStatus =
  | "pending"
  | "approved"
  | "rejected"
  | "paused"
  | "disabled"
  | "unverified";
export type CampaignStatus =
  | "draft"
  | "scheduled"
  | "running"
  | "paused"
  | "completed"
  | "cancelled";
export type RecipientStatus =
  | "pending"
  | "accepted"
  | "delivered"
  | "read"
  | "replied"
  | "failed"
  | "skipped"
  | "cancelled";

export interface WhatsAppTemplate {
  id: string;
  channel_instance_id: string | null;
  name: string;
  language: string;
  category: TemplateCategory;
  header_text: string | null;
  body_text: string;
  footer_text: string | null;
  variables: string[];
  meta_template_id: string | null;
  meta_status: TemplateMetaStatus;
  meta_rejection_reason: string | null;
  last_synced_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface TemplateInput {
  name: string;
  language?: string;
  category?: TemplateCategory;
  channel_instance_id?: string | null;
  header_text?: string | null;
  body_text: string;
  footer_text?: string | null;
  variables?: string[];
}

export interface AudienceFilters {
  sales_statuses?: ("lead" | "customer" | "inactive")[];
  tag_ids?: string[];
  owner_user_id?: string | null;
  origins?: ("whatsapp" | "instagram" | "manual")[];
}

export interface AudiencePreview {
  eligible: number;
  excluded_opted_out: number;
  excluded_no_consent: number;
  excluded_blocked: number;
  excluded_no_phone: number;
  excluded_duplicate: number;
  excluded_cooldown: number;
  sample_contacts: { id: string; name: string; phone_e164: string; sales_status: string }[];
}

export interface CampaignMetrics {
  total: number;
  pending: number;
  accepted: number;
  delivered: number;
  read: number;
  replied: number;
  failed: number;
  skipped: number;
  cancelled: number;
}

export interface WhatsAppCampaign {
  id: string;
  name: string;
  description: string | null;
  template_id: string;
  template_name: string;
  template_meta_status: TemplateMetaStatus;
  channel_instance_id: string | null;
  channel_provider: string | null;
  channel_identifier: string | null;
  status: CampaignStatus;
  audience_filters: AudienceFilters;
  audience_snapshot: Record<string, number>;
  variable_mapping: Record<string, string>;
  scheduled_for: string | null;
  rate_limit_per_minute: number;
  contact_cooldown_hours: number;
  max_recipients: number | null;
  created_by: string | null;
  approved_by: string | null;
  approved_at: string | null;
  scheduled_by: string | null;
  scheduled_at: string | null;
  paused_by: string | null;
  paused_at: string | null;
  cancelled_by: string | null;
  cancelled_at: string | null;
  started_at: string | null;
  completed_at: string | null;
  metrics: CampaignMetrics;
  created_at: string;
  updated_at: string;
}

export interface CampaignInput {
  name: string;
  description?: string | null;
  template_id: string;
  channel_instance_id?: string | null;
  audience_filters?: AudienceFilters;
  variable_mapping?: Record<string, string>;
  scheduled_for?: string | null;
  rate_limit_per_minute?: number;
  contact_cooldown_hours?: number;
  max_recipients?: number | null;
}

export interface CampaignRecipient {
  id: string;
  contact_id: string;
  contact_name: string;
  phone_e164: string;
  status: RecipientStatus;
  outbound_message_id: string | null;
  external_message_id: string | null;
  accepted_at: string | null;
  delivered_at: string | null;
  read_at: string | null;
  replied_at: string | null;
  failed_at: string | null;
  error_code: string | null;
  error_message: string | null;
  skip_reason: string | null;
  attempts: number;
}

export const TEMPLATE_STATUS_LABELS: Record<TemplateMetaStatus, string> = {
  pending: "Pendiente de Meta",
  approved: "Aprobada por Meta",
  rejected: "Rechazada por Meta",
  paused: "Pausada por Meta",
  disabled: "Desactivada",
  unverified: "Sin verificar",
};

export const CAMPAIGN_STATUS_LABELS: Record<CampaignStatus, string> = {
  draft: "Borrador",
  scheduled: "Programada",
  running: "En curso",
  paused: "Pausada",
  completed: "Completada",
  cancelled: "Cancelada",
};

export const RECIPIENT_STATUS_LABELS: Record<RecipientStatus, string> = {
  pending: "Pendiente",
  accepted: "Aceptado por API",
  delivered: "Entregado",
  read: "Leído",
  replied: "Respondió",
  failed: "Error",
  skipped: "Omitido",
  cancelled: "Cancelado",
};

export const campaignsApi = {
  listTemplates: () => api<WhatsAppTemplate[]>("/campaigns/templates"),
  createTemplate: (body: TemplateInput) =>
    api<WhatsAppTemplate>("/campaigns/templates", { method: "POST", body }),
  deleteTemplate: (id: string) =>
    api<void>(`/campaigns/templates/${id}`, { method: "DELETE" }),
  syncTemplates: () =>
    api<{ status: string }>("/campaigns/templates/sync", { method: "POST", body: {} }),
  previewAudience: (body: {
    filters: AudienceFilters;
    contact_cooldown_hours?: number;
    max_recipients?: number | null;
  }) => api<AudiencePreview>("/campaigns/audience/preview", { method: "POST", body }),
  listCampaigns: (status?: CampaignStatus | "") =>
    api<WhatsAppCampaign[]>("/campaigns" + query({ status: status || undefined })),
  createCampaign: (body: CampaignInput) =>
    api<WhatsAppCampaign>("/campaigns", { method: "POST", body }),
  approveCampaign: (id: string) =>
    api<WhatsAppCampaign>(`/campaigns/${id}/approve`, { method: "POST", body: {} }),
  scheduleCampaign: (id: string, scheduled_for?: string | null) =>
    api<WhatsAppCampaign>(`/campaigns/${id}/schedule`, {
      method: "POST",
      body: scheduled_for ? { scheduled_for } : {},
    }),
  pauseCampaign: (id: string) =>
    api<WhatsAppCampaign>(`/campaigns/${id}/pause`, { method: "POST", body: {} }),
  cancelCampaign: (id: string) =>
    api<WhatsAppCampaign>(`/campaigns/${id}/cancel`, { method: "POST", body: {} }),
  listRecipients: (id: string, status?: RecipientStatus | "") =>
    api<CampaignRecipient[]>(
      `/campaigns/${id}/recipients` + query({ status: status || undefined }),
    ),
};
