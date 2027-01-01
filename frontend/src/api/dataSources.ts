// Fuentes de datos externas (Google Sheets y API REST): /data-sources.
import { profileApi } from "./profileScope";

export type DataSourceEngine =
  | "google_sheets"
  | "rest_api"
  | "postgres"
  | "mysql"
  | "sqlserver";

export type ConnectionStatus = "pending" | "ok" | "error";

export interface ExternalDataSource {
  id: string;
  name: string;
  engine: DataSourceEngine;
  url: string;
  has_auth: boolean;
  status: ConnectionStatus;
  last_error: string | null;
  last_checked_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ExternalDataSourceIn {
  name: string;
  engine: "google_sheets" | "rest_api";
  url: string;
  auth_header?: string;
  auth_value?: string;
}

export interface SyncResult {
  status: ConnectionStatus;
  synced_count: number;
  created_count: number;
  updated_count: number;
  last_error: string | null;
  last_checked_at: string | null;
}

export function makeDataSourcesApi(agentId?: string) {
  const api = profileApi(agentId);
  return {
    list: () => api<ExternalDataSource[]>("/data-sources"),
    create: (body: ExternalDataSourceIn) =>
      api<ExternalDataSource>("/data-sources", { method: "POST", body }),
    sync: (id: string) =>
      api<SyncResult>(`/data-sources/${id}/sync`, { method: "POST" }),
    remove: (id: string) =>
      api<void>(`/data-sources/${id}`, { method: "DELETE" }),
  };
}

export const dataSourcesApi = makeDataSourcesApi();
