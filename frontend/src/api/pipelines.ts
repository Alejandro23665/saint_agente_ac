import { api, query } from "./client";

export type StageColor = "slate" | "blue" | "indigo" | "teal" | "amber" | "emerald" | "rose";
export type OpportunityStatus = "open" | "won" | "lost";
export type OpportunityOrigin = "manual" | "whatsapp" | "instagram" | "agent" | "rule";

export interface SalesStage {
  id: string;
  pipeline_id: string;
  name: string;
  position: number;
  color: StageColor;
  default_probability: number | null;
}

export interface SalesPipeline {
  id: string;
  name: string;
  description: string | null;
  position: number;
  is_archived: boolean;
  stages: SalesStage[];
  created_at: string;
  updated_at: string;
}

export interface OpportunityEvent {
  id: string;
  opportunity_id: string;
  event_type: string;
  from_stage_id: string | null;
  to_stage_id: string | null;
  from_status: string | null;
  to_status: string | null;
  note: string | null;
  source: "panel" | "agent" | "rule" | "system";
  actor_user_id: string | null;
  created_at: string;
}

export interface SalesOpportunity {
  id: string;
  pipeline_id: string;
  stage_id: string;
  contact_id: string;
  contact_name: string | null;
  contact_phone: string | null;
  conversation_id: string | null;
  catalog_item_id: string | null;
  title: string;
  interest_item: string | null;
  estimated_value: string | number | null;
  currency: string;
  owner_user_id: string | null;
  origin: OpportunityOrigin;
  probability: number | null;
  expected_close_date: string | null;
  status: OpportunityStatus;
  closed_at: string | null;
  close_reason: string | null;
  created_at: string;
  updated_at: string;
}

export interface OpportunityDetail extends SalesOpportunity {
  events: OpportunityEvent[];
}

export interface OpportunityCreateInput {
  pipeline_id: string;
  stage_id: string;
  contact_id: string;
  conversation_id?: string | null;
  title: string;
  interest_item?: string | null;
  estimated_value?: string | number | null;
  currency?: string;
  owner_user_id?: string | null;
  origin?: OpportunityOrigin;
  probability?: number | null;
  expected_close_date?: string | null;
}

export interface OpportunityPatchInput {
  stage_id?: string;
  title?: string;
  interest_item?: string | null;
  estimated_value?: string | number | null;
  currency?: string;
  owner_user_id?: string | null;
  probability?: number | null;
  expected_close_date?: string | null;
  status?: OpportunityStatus;
  close_reason?: string | null;
  note?: string | null;
}

export const STAGE_COLOR_LABELS: Record<StageColor, string> = {
  slate: "Gris pizarra",
  blue: "Azul",
  indigo: "Índigo",
  teal: "Verde azulado",
  amber: "Ámbar",
  emerald: "Esmeralda",
  rose: "Rosa sobrio",
};

export const OPPORTUNITY_STATUS_LABELS: Record<OpportunityStatus, string> = {
  open: "Abierta",
  won: "Ganada",
  lost: "Perdida",
};

export const OPPORTUNITY_ORIGIN_LABELS: Record<OpportunityOrigin, string> = {
  manual: "Manual",
  whatsapp: "WhatsApp",
  instagram: "Instagram",
  agent: "Agente IA",
  rule: "Regla",
};

export const pipelinesApi = {
  list: (include_archived = false) =>
    api<SalesPipeline[]>(`/pipelines${query({ include_archived: include_archived ? "true" : undefined })}`),
  create: (body: { name: string; description?: string | null }) =>
    api<SalesPipeline>("/pipelines", { method: "POST", body }),
  update: (id: string, body: { name?: string; description?: string | null; is_archived?: boolean }) =>
    api<SalesPipeline>(`/pipelines/${id}`, { method: "PATCH", body }),
  reorder: (ids: string[]) => api<SalesPipeline[]>("/pipelines/reorder", { method: "POST", body: { ids } }),
  createStage: (
    pipelineId: string,
    body: { name: string; color?: StageColor; default_probability?: number | null },
  ) => api<SalesStage>(`/pipelines/${pipelineId}/stages`, { method: "POST", body }),
  updateStage: (
    pipelineId: string,
    stageId: string,
    body: { name?: string; position?: number; color?: StageColor; default_probability?: number | null },
  ) => api<SalesStage>(`/pipelines/${pipelineId}/stages/${stageId}`, { method: "PATCH", body }),
  deleteStage: (pipelineId: string, stageId: string) =>
    api<void>(`/pipelines/${pipelineId}/stages/${stageId}`, { method: "DELETE" }),
  opportunities: (
    filters: {
      pipeline_id?: string;
      stage_id?: string;
      owner_user_id?: string;
      status?: string;
      origin?: string;
      contact_id?: string;
      conversation_id?: string;
      date_from?: string;
      date_to?: string;
      q?: string;
    } = {},
  ) => api<SalesOpportunity[]>(`/pipelines/opportunities${query({ ...filters })}`),
  createOpportunity: (body: OpportunityCreateInput) =>
    api<OpportunityDetail>("/pipelines/opportunities", { method: "POST", body }),
  getOpportunity: (id: string) => api<OpportunityDetail>(`/pipelines/opportunities/${id}`),
  updateOpportunity: (id: string, body: OpportunityPatchInput) =>
    api<OpportunityDetail>(`/pipelines/opportunities/${id}`, { method: "PATCH", body }),
};
