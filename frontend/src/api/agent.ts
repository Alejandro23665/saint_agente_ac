// Agente y horario: /agent y /hours (ver backend/app/api/agent.py).
import { profileApi } from "./profileScope";
import type {
  Agent,
  AgentSimulateOut,
  AgentUpdateIn,
  AgentVersion,
  CustomIntentInput,
  Hours,
  HoursIn,
  IntentSettings,
  SimulateMessage,
} from "./types";

export function makeAgentApi(agentId?: string) {
  const api = profileApi(agentId);
  return {
    list: () => api<AgentCard[]>("/agents"),
    create: (name: string) => api<AgentCard>("/agents", { method: "POST", body: { name } }),
    pause: (id: string) => api<AgentCard>(`/agents/${id}/pause`, { method: "POST" }),
    activate: (id: string, expectedActiveId: string | null) =>
      api<AgentCard>(`/agents/${id}/activate`, {
        method: "POST",
        body: { expected_active_id: expectedActiveId },
      }),
    intents: () => api<IntentSettings>("/agent/intents"),
    saveIntents: (enabled: Record<string, string>, changes?: {
      removed: string[]; restored: string[]; custom?: Record<string, CustomIntentInput>;
    }) =>
      api<IntentSettings>("/agent/intents", { method: "PUT", body: { enabled, ...changes } }),
    get: () => api<Agent>("/agent"),
    // Cada cambio de instrucciones crea una versión nueva.
    update: (changes: AgentUpdateIn) => api<Agent>("/agent", { method: "PATCH", body: changes }),
    defaultInstructions: () => api<{ instructions: string }>("/agent/default-instructions"),
    versions: () => api<AgentVersion[]>("/agent/versions"),
    restore: (version: number) => api<Agent>(`/agent/versions/${version}/restore`, { method: "POST" }),
    simulate: (messages: SimulateMessage[]) =>
      api<AgentSimulateOut>("/agent/simulate", { method: "POST", body: { messages } }),
    hours: () => api<Hours>("/hours"),
    setHours: (hours: HoursIn) => api<Hours>("/hours", { method: "PUT", body: hours }),
  };
}

export const agentApi = makeAgentApi();

export interface AgentCard {
  id: string;
  name: string;
  version: number;
  is_active: boolean;
  updated_at: string;
  can_edit: boolean;
}
