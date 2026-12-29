import { api, query } from "./client";

export const STATUSES = {
  new: "Nuevo", in_progress: "En progreso", waiting_customer: "Esperando al cliente",
  waiting_team: "Esperando al equipo", resolved: "Resuelto", closed: "Cerrado",
} as const;
export const PRIORITIES = { low: "Baja", normal: "Normal", high: "Alta", urgent: "Urgente" } as const;
export const CATEGORIES = {
  general: "General", technical: "Técnico", billing: "Facturación", complaint: "Reclamo",
  account: "Cuenta", other: "Otro",
} as const;
export type TicketStatus = keyof typeof STATUSES;
export type Priority = keyof typeof PRIORITIES;
export type Category = keyof typeof CATEGORIES;
export const active = (status: TicketStatus) => status !== "resolved" && status !== "closed";

export interface Ticket {
  id: string;
  contact_id: string;
  contact_name: string | null;
  conversation_id: string | null;
  opportunity_id: string | null;
  owner_user_id: string | null;
  owner_name: string | null;
  subject: string;
  description: string;
  category: Category;
  priority: Priority;
  status: TicketStatus;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
  closed_at: string | null;
}
export interface TicketEvent {
  id: string;
  kind: string;
  actor_name: string | null;
  actor_user_id: string | null;
  body: string | null;
  details: Record<string, unknown>;
  message_id: string | null;
  conversation_id: string | null;
  message_status: string | null;
  content_type: string | null;
  media_available: boolean;
  created_at: string;
}
export interface TicketDetail extends Ticket { events: TicketEvent[]; events_next_offset: number | null; }
export type TicketFields = Pick<Ticket, "subject" | "description" | "category" | "priority" |
  "owner_user_id" | "conversation_id" | "opportunity_id">;
export interface Suggestion {
  category: Category | null;
  summary: string | null;
  suggested_reply: string | null;
  requires_human: boolean;
  reason: string | null;
  sources: string[];
}

export const supportApi = {
  list: (filters: Record<string, string | number | undefined> = {}) =>
    api<{ items: Ticket[]; next_offset: number | null }>(`/support${query(filters)}`),
  get: (id: string, events_offset?: number) => api<TicketDetail>(`/support/${id}${query({ events_offset })}`),
  create: (body: TicketFields & { contact_id: string; request_id: string }) =>
    api<TicketDetail>("/support", { method: "POST", body }),
  patch: (id: string, body: Partial<TicketFields> & { status?: TicketStatus; expected_updated_at: string }) =>
    api<TicketDetail>(`/support/${id}`, { method: "PATCH", body }),
  note: (id: string, text: string, request_id: string) =>
    api<TicketDetail>(`/support/${id}/notes`, { method: "POST", body: { text, request_id } }),
  reply: (id: string, text: string, request_id: string) =>
    api<{ message_id: string; conversation_id: string; queued_now: boolean }>(
      `/support/${id}/reply`, { method: "POST", body: { text, request_id } }),
  attach: (id: string, message_id: string, request_id: string) =>
    api<TicketDetail>(`/support/${id}/attachments`, { method: "POST", body: { message_id, request_id } }),
  escalate: (id: string, reason: string) =>
    api<TicketDetail>(`/support/${id}/escalate`, { method: "POST", body: { reason } }),
  suggest: (id: string) => api<Suggestion>(`/support/${id}/suggest`, { method: "POST" }),
};
