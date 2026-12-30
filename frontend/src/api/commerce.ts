import { api, query } from "./client";

export type QuoteStatus = "draft" | "sent" | "accepted" | "rejected" | "expired" | "cancelled";
export type OrderStatus =
  | "pending"
  | "confirmed"
  | "in_progress"
  | "ready"
  | "delivered"
  | "cancelled";

export interface QuoteItemInput {
  catalog_item_id?: string | null;
  name?: string | null;
  description?: string | null;
  quantity: number | string;
  unit_price?: number | string | null;
  discount_amount?: number | string;
}

export interface QuoteItem {
  id: string;
  catalog_item_id: string | null;
  position: number;
  name: string;
  description: string | null;
  quantity: string;
  unit_price: string;
  discount_amount: string;
  line_total: string;
}

export interface QuoteVersion {
  id: string;
  version: number;
  snapshot: Record<string, unknown>;
  created_by: string | null;
  created_at: string;
}

export interface Quote {
  id: string;
  quote_number: string;
  contact_id: string;
  contact_name: string;
  opportunity_id: string | null;
  opportunity_title: string | null;
  conversation_id: string | null;
  title: string;
  status: QuoteStatus;
  version: number;
  currency: string;
  subtotal: string;
  discount_amount: string;
  tax_rate: string;
  tax_amount: string;
  total: string;
  valid_until: string | null;
  notes: string | null;
  requires_human_approval: boolean;
  approved_by: string | null;
  approved_at: string | null;
  sent_by: string | null;
  sent_at: string | null;
  source: "panel" | "agent";
  order_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface QuoteDetail extends Quote {
  items: QuoteItem[];
  versions: QuoteVersion[];
  tenant_name: string;
  contact_phone: string | null;
  contact_email: string | null;
  disclaimer: string;
}

export interface QuoteCreateInput {
  contact_id: string;
  opportunity_id?: string | null;
  conversation_id?: string | null;
  title: string;
  currency?: string;
  discount_amount?: number | string;
  tax_rate?: number | string;
  valid_until?: string | null;
  notes?: string | null;
  requires_human_approval?: boolean;
  items: QuoteItemInput[];
}

export interface SalesOrder {
  id: string;
  order_number: string;
  quote_id: string | null;
  quote_number: string | null;
  contact_id: string;
  contact_name: string;
  opportunity_id: string | null;
  opportunity_title: string | null;
  conversation_id: string | null;
  status: OrderStatus;
  currency: string;
  subtotal: string;
  discount_amount: string;
  tax_amount: string;
  total: string;
  items_snapshot: {
    name: string;
    quantity: string;
    unit_price: string;
    line_total: string;
  }[];
  operational_notes: string | null;
  payment_confirmed: boolean;
  created_at: string;
  updated_at: string;
}

export const QUOTE_STATUS_LABELS: Record<QuoteStatus, string> = {
  draft: "Borrador",
  sent: "Enviada",
  accepted: "Aceptada",
  rejected: "Rechazada",
  expired: "Vencida",
  cancelled: "Cancelada",
};

export const ORDER_STATUS_LABELS: Record<OrderStatus, string> = {
  pending: "Pendiente",
  confirmed: "Confirmado",
  in_progress: "En preparación",
  ready: "Listo",
  delivered: "Entregado",
  cancelled: "Cancelado",
};

export const commerceApi = {
  listQuotes: (params?: { status?: QuoteStatus | ""; contact_id?: string; opportunity_id?: string }) =>
    api<Quote[]>(
      "/quotes" +
        query({
          status: params?.status || undefined,
          contact_id: params?.contact_id || undefined,
          opportunity_id: params?.opportunity_id || undefined,
        }),
    ),
  getQuote: (id: string) => api<QuoteDetail>(`/quotes/${id}`),
  createQuote: (body: QuoteCreateInput) => api<QuoteDetail>("/quotes", { method: "POST", body }),
  approveQuote: (id: string) => api<QuoteDetail>(`/quotes/${id}/approve`, { method: "POST", body: {} }),
  changeQuoteStatus: (id: string, status: QuoteStatus) =>
    api<QuoteDetail>(`/quotes/${id}/status`, { method: "POST", body: { status } }),
  convertToOrder: (id: string, operational_notes?: string | null) =>
    api<SalesOrder>(`/quotes/${id}/order`, {
      method: "POST",
      body: operational_notes ? { operational_notes } : {},
    }),
  listOrders: (params?: { status?: OrderStatus | ""; contact_id?: string }) =>
    api<SalesOrder[]>(
      "/orders" +
        query({
          status: params?.status || undefined,
          contact_id: params?.contact_id || undefined,
        }),
    ),
  updateOrder: (id: string, body: { status?: OrderStatus; operational_notes?: string | null }) =>
    api<SalesOrder>(`/orders/${id}`, { method: "PATCH", body }),
};
