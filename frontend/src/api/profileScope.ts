import { useMemo } from "react";
import { useSearchParams } from "react-router-dom";

import { api } from "./client";

export function profileApi(agentId?: string) {
  if (!agentId) return api;
  return function request<T>(path: string, options?: Parameters<typeof api>[1]) {
    const query = new URLSearchParams({ agent_id: agentId });
    return api<T>(`${path}${path.includes("?") ? "&" : "?"}${query}`, options);
  };
}

export function profileLink(path: string, agentId?: string | null) {
  if (!agentId) return path;
  const query = new URLSearchParams({ perfil: agentId });
  return `${path}${path.includes("?") ? "&" : "?"}${query}`;
}

export function useProfileApi<T>(factory: (agentId?: string) => T): T {
  const [params] = useSearchParams();
  const agentId = params.get("perfil") ?? undefined;
  return useMemo(() => factory(agentId), [agentId, factory]);
}

export function useProfileId() {
  const [params] = useSearchParams();
  return params.get("perfil");
}
