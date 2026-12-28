import { api, query } from "./client";

export type SalesStatus = "lead" | "customer" | "inactive";
export type CustomerOrigin = "manual" | "whatsapp" | "instagram";
export type ChannelPreference = Exclude<CustomerOrigin, "manual">;
export type Consent = "unknown" | "granted" | "withdrawn";
export type FieldKind = "text" | "number" | "date" | "boolean";
export type ActivityKind = "note" | "task";
export type CustomValue = string | number | boolean | null;

export interface Page<T> {
  items: T[];
  after: string | null;
}

export interface CustomerCard {
  id: string;
  name: string | null;
  phone: string | null;
  email: string | null;
  company: string | null;
  origin: CustomerOrigin;
  status: SalesStatus;
  owner_user_id: string | null;
  last_seen_at: string | null;
}

export interface Tag { id: string; name: string }
export interface CustomField extends Tag { kind: FieldKind; is_active: boolean }

export interface Customer extends CustomerCard {
  location: string | null;
  first_seen_at: string;
  consent: Consent;
  consent_at: string | null;
  consent_evidence: string | null;
  preferred_channel: ChannelPreference | null;
  ai_context_allowed: boolean;
  tags: Tag[];
  values: Record<string, CustomValue>;
  duplicates: { customer: CustomerCard; matches: ("phone" | "email")[] }[];
}

export interface CustomerInput {
  name?: string | null;
  phone?: string | null;
  email?: string | null;
  company?: string | null;
  location?: string | null;
  status?: SalesStatus;
  owner_user_id?: string | null;
  preferred_channel?: ChannelPreference | null;
  consent?: Exclude<Consent, "unknown">;
  consent_evidence?: string | null;
  ai_context_allowed?: boolean;
  tag_ids?: string[];
  values?: Record<string, CustomValue>;
}

export interface Activity {
  id: string;
  kind: ActivityKind;
  body: string;
  due_on: string | null;
  completed_at: string | null;
  created_at: string;
  created_by: string | null;
}

export interface ConversationRecord {
  id: string;
  status: "open" | "closed";
  created_at: string;
  last_message_at: string | null;
}

interface Filters {
  q?: string;
  status?: string;
  origin?: string;
  owner?: string;
  tag?: string;
  after?: string | null;
}

export const crmApi = {
  list: (filters: Filters) => api<Page<CustomerCard>>(`/customers${query({ ...filters })}`),
  get: (id: string) => api<Customer>(`/customers/${id}`),
  create: (body: CustomerInput & { name: string; origin: "manual" | "whatsapp" }) =>
    api<Customer>("/customers", { method: "POST", body }),
  update: (id: string, body: CustomerInput) => api<Customer>(`/customers/${id}`, { method: "PATCH", body }),
  tags: () => api<Tag[]>("/customers/tags"),
  createTag: (name: string) => api<Tag>("/customers/tags", { method: "POST", body: { name } }),
  updateTag: (id: string, name: string) =>
    api<Tag>(`/customers/tags/${id}`, { method: "PATCH", body: { name } }),
  deleteTag: (id: string) => api<void>(`/customers/tags/${id}`, { method: "DELETE" }),
  fields: () => api<CustomField[]>("/customers/fields"),
  createField: (name: string, kind: FieldKind) =>
    api<CustomField>("/customers/fields", { method: "POST", body: { name, kind } }),
  updateField: (id: string, name: string, is_active: boolean) =>
    api<CustomField>(`/customers/fields/${id}`, { method: "PATCH", body: { name, is_active } }),
  history: (id: string, after?: string) =>
    api<Page<ConversationRecord>>(`/customers/${id}/conversations${query({ after })}`),
  activities: (id: string, filters: { kind?: ActivityKind; pending?: boolean; after?: string } = {}) =>
    api<Page<Activity>>(`/customers/${id}/activities${query({ ...filters })}`),
  addActivity: (id: string, kind: ActivityKind, body: string, due_on: string | null) =>
    api<Activity>(`/customers/${id}/activities`, { method: "POST", body: { kind, body, due_on } }),
  toggleTask: (id: string, taskId: string, completed: boolean) =>
    api<Activity>(`/customers/${id}/activities/${taskId}`, { method: "PATCH", body: { completed } }),
};

export const SALES_STATUS: Record<SalesStatus, string> = {
  lead: "Prospecto", customer: "Cliente", inactive: "Inactivo",
};

export const CRM_ORIGIN: Record<CustomerOrigin, string> = {
  manual: "Manual", whatsapp: "WhatsApp", instagram: "Instagram",
};

export const FIELD_KINDS: Record<FieldKind, string> = {
  text: "Texto", number: "Número", date: "Fecha", boolean: "Sí o no",
};
