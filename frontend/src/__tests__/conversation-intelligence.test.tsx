import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { MemoryRouter } from "react-router-dom";
import * as agentModule from "../api/agent";

const { agentApi } = agentModule;
import type { Conversation, IntentSettings } from "../api/types";
import { ConversationInsights } from "../components/ConversationInsights";
import { ToastProvider } from "../components/Toast";
import { AgentIntents } from "../pages/AgentIntents";

const settings: IntentSettings = {
  can_edit: true,
  categories: [
    { id: "price", label: "Solicitud de precio", enabled: true },
    { id: "purchase", label: "Interés de compra", enabled: true },
    { id: "unknown", label: "Intención desconocida", enabled: true },
  ],
};

test("muestra inferencias, confianza y preguntas pendientes en la bandeja", () => {
  const conversation: Pick<Conversation, "intelligence" | "analysis_pending"> = {
    analysis_pending: true,
    intelligence: {
      intent_label: "Cotización", intent_confidence: 0.9, sentiment: "negative",
      sentiment_confidence: 0.8, source: "model", summary: "El cliente pidió una cafetera.",
      needs: ["Cafetera para un negocio"], open_questions: ["Precio con envío"],
      opportunities: ["Quizá le interese un modelo mayor"],
      escalation_signals: ["Pidió atención urgente"], automated_detected: true,
      updated_at: "2026-12-27T16:40:00Z",
    },
  };
  render(<ConversationInsights conversation={conversation} />);
  expect(screen.getByRole("status")).toHaveTextContent("Actualizando análisis");
  expect(screen.getByText(/Inferencias de IA/)).toBeVisible();
  expect(screen.getByText("Cotización · 90 % de confianza")).toBeVisible();
  expect(screen.getByText("Negativo · 80 % de confianza")).toBeVisible();
  expect(screen.getByText("Precio con envío")).toBeVisible();
  expect(screen.getByText("Pidió atención urgente")).toBeVisible();
  expect(screen.getByText(/aviso automatizado/)).toBeVisible();
});

test("abre una sección desde el resumen y muestra todos sus elementos", async () => {
  const user = userEvent.setup();
  const conversation: Pick<Conversation, "intelligence"> = {
    intelligence: {
      intent_label: "Consulta", intent_confidence: null, sentiment: "neutral",
      sentiment_confidence: null, source: "model", summary: "Quiere una cafetera.",
      needs: ["Entrega en la oficina", "Garantía extendida"], open_questions: [],
      opportunities: [], escalation_signals: [], automated_detected: false,
      updated_at: "2026-12-27T16:40:00Z",
    },
  };
  render(<ConversationInsights conversation={conversation} />);
  expect(screen.getByText("Entrega en la oficina")).toBeVisible();
  expect(screen.queryByText("Garantía extendida")).not.toBeInTheDocument();
  const needs = screen.getByRole("button", { name: /Necesidades/ });
  await user.click(needs);
  expect(needs).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByText("Garantía extendida")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Resumen" }));
  expect(screen.getByText("Quiere una cafetera.")).toBeVisible();
});

test("un administrador cambia el nombre visible y desactiva una categoría", async () => {
  const user = userEvent.setup();
  vi.spyOn(agentApi, "intents").mockResolvedValue(settings);
  const save = vi.spyOn(agentApi, "saveIntents").mockResolvedValue(settings);
  vi.spyOn(agentModule, "makeAgentApi").mockReturnValue(agentApi);
  render(<MemoryRouter><ToastProvider><AgentIntents /></ToastProvider></MemoryRouter>);
  const name = await screen.findByRole("textbox", { name: "Nombre visible de Solicitud de precio" });
  await user.clear(name);
  await user.type(name, "Cotización");
  await user.click(screen.getByRole("button", { name: /^Interés de compra/ }));
  expect(screen.getByText("Quiero pedir dos unidades. ¿Cómo hago el pedido?")).toBeVisible();
  expect(screen.getByRole("textbox", { name: "Nombre visible de Interés de compra" })).toBeEnabled();
  await user.click(screen.getByRole("checkbox", { name: "Interés de compra" }));
  expect(screen.getByRole("checkbox", { name: "Intención desconocida" })).toBeDisabled();
  await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
  await waitFor(() => expect(save).toHaveBeenCalledWith({ price: "Cotización" }));
});

test("un asesor puede consultar categorías sin editarlas", async () => {
  vi.spyOn(agentApi, "intents").mockResolvedValue({ ...settings, can_edit: false });
  vi.spyOn(agentModule, "makeAgentApi").mockReturnValue(agentApi);
  render(<MemoryRouter><ToastProvider><AgentIntents /></ToastProvider></MemoryRouter>);
  expect(await screen.findByRole("checkbox", { name: "Solicitud de precio" })).toBeDisabled();
  expect(screen.queryByRole("button", { name: "Guardar cambios" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Eliminar motivo" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Agregar motivo" })).not.toBeInTheDocument();
});

test("un motivo eliminado se guarda fuera de la lista y se puede restaurar inactivo", async () => {
  const user = userEvent.setup();
  const inactive = settings.categories.map((entry) =>
    entry.id === "price" ? { ...entry, enabled: false } : entry,
  );
  vi.spyOn(agentApi, "intents").mockResolvedValue(settings);
  const save = vi.spyOn(agentApi, "saveIntents")
    .mockResolvedValueOnce({ ...settings, categories: inactive, removed: ["price"] })
    .mockResolvedValueOnce({ ...settings, categories: inactive, removed: [] });
  vi.spyOn(agentModule, "makeAgentApi").mockReturnValue(agentApi);
  render(<MemoryRouter><ToastProvider><AgentIntents /></ToastProvider></MemoryRouter>);
  await user.click(await screen.findByRole("button", { name: "Eliminar motivo" }));
  expect(screen.queryByRole("checkbox", { name: "Solicitud de precio" })).not.toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
  await waitFor(() => expect(save).toHaveBeenNthCalledWith(
    1, { purchase: "Interés de compra" }, { removed: ["price"], restored: [] },
  ));
  await user.click(screen.getByText("Motivos eliminados (1)"));
  await user.click(screen.getByRole("button", { name: "Restaurar Solicitud de precio" }));
  expect(screen.getByRole("checkbox", { name: "Solicitud de precio" })).not.toBeChecked();
  await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
  await waitFor(() => expect(save).toHaveBeenNthCalledWith(
    2, { purchase: "Interés de compra" }, { removed: [], restored: ["price"] },
  ));
});

test("un administrador agrega y guarda un motivo con su criterio de detección", async () => {
  const user = userEvent.setup();
  vi.spyOn(agentApi, "intents").mockResolvedValue(settings);
  const save = vi.spyOn(agentApi, "saveIntents").mockImplementation(async (_enabled, changes) => ({
    ...settings,
    categories: [
      ...settings.categories,
      ...Object.entries(changes?.custom ?? {}).map(([id, category]) => ({ id, ...category })),
    ],
  }));
  vi.spyOn(agentModule, "makeAgentApi").mockReturnValue(agentApi);
  render(<MemoryRouter><ToastProvider><AgentIntents /></ToastProvider></MemoryRouter>);
  await user.click(await screen.findByRole("button", { name: "Agregar motivo" }));
  await user.type(screen.getByRole("textbox", { name: "Nombre del motivo" }), "Demostración");
  await user.type(screen.getByRole("textbox", { name: "¿Cuándo debe reconocerlo Saint?" }), "Pide ver el producto en acción.");
  await user.click(screen.getByRole("button", { name: "Añadir a la lista" }));
  expect(screen.getByRole("checkbox", { name: "Demostración" })).toBeChecked();
  await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
  await waitFor(() => expect(save).toHaveBeenCalledOnce());
  expect(Object.values(save.mock.calls[0][1]?.custom ?? {})).toEqual([{
    label: "Demostración", description: "Pide ver el producto en acción.", example: "", enabled: true,
  }]);
});
