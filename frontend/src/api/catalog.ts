// Catálogo de productos y servicios: /catalog (ver backend/app/api/catalog.py).
import { profileApi } from "./profileScope";

export type CatalogItemType = "product" | "service";

export interface CatalogItem {
  id: string;
  sku: string | null;
  name: string;
  description: string | null;
  item_type: CatalogItemType;
  price: number | null;
  currency: string;
  stock: number | null;
  category: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface CatalogItemIn {
  name: string;
  description?: string | null;
  item_type?: CatalogItemType;
  price?: number | null;
  currency?: string;
  stock?: number | null;
  sku?: string | null;
  category?: string | null;
  is_active?: boolean;
}

export type CatalogItemPatch = Partial<CatalogItemIn>;

export function makeCatalogApi(agentId?: string) {
  const api = profileApi(agentId);
  return {
    list: () => api<CatalogItem[]>("/catalog"),
    create: (body: CatalogItemIn) => api<CatalogItem>("/catalog", { method: "POST", body }),
    bulkCreate: (items: CatalogItemIn[]) =>
      api<CatalogItem[]>("/catalog/bulk", { method: "POST", body: { items } }),
    update: (id: string, body: CatalogItemPatch) =>
      api<CatalogItem>(`/catalog/${id}`, { method: "PATCH", body }),
    remove: (id: string) => api<void>(`/catalog/${id}`, { method: "DELETE" }),
  };
}

export const catalogApi = makeCatalogApi();
