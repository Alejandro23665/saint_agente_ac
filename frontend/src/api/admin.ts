// Panel Superadmin (lado de la plataforma): /admin/...
import { api, query } from "./client";
import type {
  AddSuperadminResult,
  AdminTenant,
  AdminTenantUpdateIn,
  AdminUser,
  NewRegistrationLink,
  RegistrationLink,
  ResetPasswordResult,
  SubscriptionStatus,
} from "./types";

export const adminApi = {
  tenants: () => api<AdminTenant[]>("/admin/tenants"),
  updateTenant: (id: string, body: AdminTenantUpdateIn) =>
    api<AdminTenant>(`/admin/tenants/${id}`, { method: "PATCH", body }),
  users: (q?: string) => api<AdminUser[]>(`/admin/users${query({ q })}`),
  resetPassword: (userId: string) =>
    api<ResetPasswordResult>(`/admin/users/${userId}/reset-password`, { method: "POST" }),
  addSuperadmin: (body: { full_name: string; email: string }) =>
    api<AddSuperadminResult>("/admin/users/superadmin", { method: "POST", body }),
  setPlatformAdmin: (userId: string, is_platform_admin: boolean) =>
    api<void>(`/admin/users/${userId}/admin`, { method: "PATCH", body: { is_platform_admin } }),
  links: () => api<RegistrationLink[]>("/admin/registration-links"),
  create: (body: {
    plan?: string | null;
    initial_status?: SubscriptionStatus;
    trial_days?: number | null;
    expires_in_days?: number;
  }) => api<NewRegistrationLink>("/admin/registration-links", { method: "POST", body }),
  revoke: (id: string) => api<void>(`/admin/registration-links/${id}`, { method: "DELETE" }),
};
