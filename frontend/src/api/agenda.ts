import { api, query } from "./client";

export const APPOINTMENT_STATES = {
  requested: "Solicitada", confirmed: "Confirmada", completed: "Completada",
  cancelled: "Cancelada", no_show: "No asistió",
} as const;
export type AppointmentStatus = keyof typeof APPOINTMENT_STATES;
export type Ranges = string[][];
export interface AgendaSettings {
  enabled: boolean; ai_booking: boolean; ai_auto_confirm: boolean;
  days: Record<string, Ranges>; exceptions: Record<string, Ranges>;
  min_notice_minutes: number; max_days: number; timezone: string; can_edit: boolean;
}
export type AgendaConfig = Omit<AgendaSettings, "timezone" | "can_edit">;
export interface ServiceFields {
  name: string; description: string; duration_minutes: number; buffer_minutes: number; is_active: boolean;
}
export interface AgendaService extends ServiceFields { id: string; archived_at: string | null; }
export interface Slot { starts_at: string; ends_at: string; }
export interface Appointment extends Slot {
  id: string; contact_id: string; contact_name: string; conversation_id: string | null;
  service_id: string; service_name: string; timezone: string;
  status: AppointmentStatus; source: "panel" | "ai"; created_at: string; updated_at: string;
}
export interface AgendaEvent {
  id: string; kind: "created" | "rescheduled" | "status_changed"; actor_user_id: string | null;
  details: Record<string, unknown>; created_at: string;
}
export interface Detail extends Appointment { events: AgendaEvent[]; }
export interface AppointmentInput {
  contact_id: string; service_id: string; conversation_id: string | null; starts_at: string; request_id: string;
}
export const agendaApi = {
  settings: () => api<AgendaSettings>("/appointments/settings"),
  saveSettings: (body: AgendaConfig) => api<AgendaSettings>("/appointments/settings", { method: "PUT", body }),
  services: () => api<AgendaService[]>("/appointments/services"),
  saveService: (body: ServiceFields, id?: string) => api<AgendaService>(id ? `/appointments/services/${id}` : "/appointments/services", { method: id ? "PUT" : "POST", body }),
  archive: (id: string) => api<AgendaService>(`/appointments/services/${id}/archive`, { method: "POST" }),
  slots: (service_id: string, day: string, appointment_id?: string) =>
    api<Slot[]>(`/appointments/slots${query({ service_id, day, appointment_id })}`),
  list: (filters: Record<string, string | number | undefined>) =>
    api<{ items: Appointment[]; next_offset: number | null }>(`/appointments${query(filters)}`),
  get: (id: string) => api<Detail>(`/appointments/${id}`),
  create: (body: AppointmentInput) => api<Detail>("/appointments", { method: "POST", body }),
  reschedule: (id: string, service_id: string, starts_at: string, expected_updated_at: string) =>
    api<Detail>(`/appointments/${id}/schedule`, { method: "PUT", body: { service_id, starts_at, expected_updated_at } }),
  status: (id: string, status: AppointmentStatus, expected_updated_at: string) =>
    api<Detail>(`/appointments/${id}/status`, { method: "PUT", body: { status, expected_updated_at } }),
};
