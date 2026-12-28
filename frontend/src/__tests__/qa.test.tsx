import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";

import { App } from "../App";
import { storeSession } from "../api/client";
import type { EvaluationRunDetail, QAProposal, QATestCase } from "../api/qa";
import { SessionProvider } from "../auth/session";
import { ToastProvider } from "../components/Toast";

const ME = { id: "u1", email: "andre@saint.ai", full_name: "Andre Pérez" };

function json(status: number, body: unknown): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function renderApp(path = "/calidad") {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <SessionProvider>
        <ToastProvider>
          <App />
        </ToastProvider>
      </SessionProvider>
    </MemoryRouter>,
  );
}

afterEach(() => {
  vi.restoreAllMocks();
  storeSession(null);
  localStorage.clear();
  sessionStorage.clear();
});

test("crea un caso de prueba, ejecuta lote determinista, compara versiones y aprueba mejora", async () => {
  let cases: QATestCase[] = [];
  let proposals: QAProposal[] = [
    {
      id: "p1",
      kind: "instructions",
      title: "Aclarar devoluciones",
      rationale: "Falla detectada en pruebas",
      proposed_content: "Indica siempre el plazo de 15 días para devoluciones con factura.",
      source_run_id: null,
      status: "pending",
      created_by: "u1",
      reviewed_by: null,
      reviewed_at: null,
      applied_agent_version: null,
      created_at: "2026-12-28T02:00:00Z",
    },
  ];
  const runDetail: EvaluationRunDetail = {
    id: "run1",
    agent_id: "ag1",
    agent_version: 2,
    mode: "batch",
    judge_mode: "deterministic_only",
    status: "completed",
    total_cases: 1,
    passed_cases: 1,
    failed_cases: 0,
    total_input_tokens: 120,
    total_output_tokens: 45,
    avg_latency_ms: 310,
    created_by: "u1",
    created_at: "2026-12-28T02:01:00Z",
    results: [
      {
        id: "res1",
        run_id: "run1",
        test_case_id: "tc1",
        case_name: "Horarios",
        agent_reply: "Atendemos de lunes a sábado de 8am a 6pm.",
        handoff_triggered: false,
        handoff_note: null,
        sources_used: 1,
        simulated_rule_actions: [],
        deterministic_checks: {
          kind: "deterministic",
          passed: true,
          non_empty_ok: true,
          length_ok: true,
          data_protection_ok: true,
          expected_keywords_ok: true,
          missing_keywords: [],
          forbidden_keywords_ok: true,
          found_forbidden_keywords: [],
          allowed_actions_ok: true,
          disallowed_actions: [],
          forbidden_actions_ok: true,
          triggered_forbidden_actions: [],
          triggered_actions: [],
        },
        llm_evaluation: null,
        passed: true,
        input_tokens: 120,
        output_tokens: 45,
        latency_ms: 310,
        created_at: "2026-12-28T02:01:00Z",
      },
    ],
  };

  const tenant = { id: "ten1", name: "Panadería Prueba", slug: "panaderia", role: "owner" };
  const session = {
    access_token: "pase",
    expires_at: new Date(Date.now() + 900_000).toISOString(),
    user: ME,
    tenants: [tenant],
    active_tenant: tenant,
  };

  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const u = new URL(String(input), "http://x");
    const method = init?.method ?? "GET";
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;

    if (u.pathname === "/auth/refresh") return json(200, session);
    if (u.pathname === "/events") return new Response(null, { status: 503 });
    if (u.pathname === "/agent/versions") {
      return json(200, [
        { version: 2, instructions: "v2", tone: "cercano", use_emojis: true, rules: "", handoff_instructions: "", created_at: "2026-12-28T02:00:00Z", created_by: "Andre", is_current: true },
        { version: 1, instructions: "v1", tone: "cercano", use_emojis: true, rules: "", handoff_instructions: "", created_at: "2026-12-27T02:00:00Z", created_by: "Andre", is_current: false },
      ]);
    }
    if (u.pathname === "/qa/cases" && method === "GET") return json(200, cases);
    if (u.pathname === "/qa/cases" && method === "POST") {
      const created: QATestCase = {
        id: "tc1",
        ...body,
        description: null,
        simulation_context: {},
        is_active: true,
        created_at: "2026-12-28T02:00:00Z",
        updated_at: "2026-12-28T02:00:00Z",
      };
      cases = [created];
      return json(201, created);
    }
    if (u.pathname === "/qa/evaluations" && method === "GET") return json(200, [runDetail]);
    if (u.pathname === "/qa/evaluations" && method === "POST") return json(201, runDetail);
    if (u.pathname === "/qa/compare") {
      return json(200, {
        version_a: 1,
        version_b: 2,
        run_a_id: "r0",
        run_b_id: "run1",
        pass_rate_a: 1,
        pass_rate_b: 0.5,
        regressions: ["Horarios"],
        improvements: [],
        unchanged: [],
      });
    }
    if (u.pathname === "/qa/feedback") return json(200, []);
    if (u.pathname === "/qa/proposals" && method === "GET") return json(200, proposals);
    if (u.pathname === "/qa/proposals/p1/approve" && method === "POST") {
      proposals = proposals.map((p) =>
        p.id === "p1" ? { ...p, status: "approved", applied_agent_version: 3 } : p,
      );
      return json(200, proposals[0]);
    }
    return json(200, []);
  });

  renderApp("/calidad");
  const user = userEvent.setup();

  await user.click(await screen.findByRole("button", { name: "Nuevo caso de prueba" }));
  const modal = await screen.findByRole("dialog", { name: "Nuevo caso de prueba" });
  await user.type(within(modal).getByLabelText("Nombre del caso"), "Horarios");
  await user.type(within(modal).getByLabelText("Mensaje de entrada del cliente"), "¿A qué hora abren?");
  await user.click(within(modal).getByRole("button", { name: "Guardar caso" }));

  expect(await screen.findByText("Horarios")).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Ejecutar lote completo" }));
  expect(await screen.findByText("Validación determinista")).toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: /Evaluaciones y versiones/ }));
  await user.selectOptions(screen.getByLabelText("Versión base (A)"), "1");
  await user.selectOptions(screen.getByLabelText("Versión nueva (B)"), "2");
  await user.click(screen.getByRole("button", { name: "Comparar" }));
  expect(await screen.findByText("Regresiones detectadas")).toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: /Calificaciones y mejoras/ }));
  expect(await screen.findByText("Aclarar devoluciones")).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Aprobar" }));
  expect(await screen.findByText("Aplicada como versión v3")).toBeInTheDocument();
});
