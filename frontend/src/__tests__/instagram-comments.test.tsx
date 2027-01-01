import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";

import { App } from "../App";
import { storeSession } from "../api/client";
import type { IgComment, IgCommentDetail } from "../api/instagramComments";
import { SessionProvider } from "../auth/session";
import { ToastProvider } from "../components/Toast";

const ME = { id: "u1", email: "andre@saint.ai", full_name: "Andre Pérez" };

function json(status: number, body: unknown): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function renderApp(path = "/instagram/comentarios") {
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

test("muestra comentario de Instagram, genera borrador IA sin enviarlo y diferencia respuesta pública/privada", async () => {
  const baseComment: IgComment = {
    id: "igc1",
    channel_instance_id: "inst1",
    account_username: "@panaderia_ig",
    external_comment_id: "17999001",
    parent_comment_id: null,
    media_id: "media_1",
    media_product_type: "FEED",
    media_caption: null,
    media_permalink: null,
    author_ig_id: "999",
    author_username: "sofia_cliente",
    text: "¿Hacen envíos hoy?",
    commented_at: "2026-12-28T10:00:00Z",
    status: "pending",
    needs_attention: true,
    assigned_user_id: null,
    public_reply_count: 0,
    private_reply_sent: false,
    can_public_reply: true,
    can_private_reply: true,
    private_reply_unavailable_reason: null,
    ai_draft_text: null,
    ai_draft_generated_at: null,
    ai_draft_sources: [],
    last_error: null,
    created_at: "2026-12-28T10:00:00Z",
    updated_at: "2026-12-28T10:00:00Z",
  };
  let detail: IgCommentDetail = { ...baseComment, replies: [], events: [] };

  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      const method = init?.method ?? "GET";
      if (url.endsWith("/auth/refresh")) {
        return json(200, {
          access_token: "tok",
          expires_in: 900,
          user: ME,
          active_tenant: { id: "t1", name: "Panadería Central", role: "owner" },
          tenants: [{ id: "t1", name: "Panadería Central", role: "owner" }],
        });
      }
      if (url.endsWith("/events")) return new Response("", { status: 200 });
      if (url.endsWith("/conversations/counts")) return json(200, { open: 1, waiting: 0, closed: 0 });
      if (url.endsWith("/numbers")) return json(200, []);
      if (url.endsWith("/instagram")) return json(200, []);
      if (url.endsWith("/agent")) return json(200, { version: 2, name: "Saint" });
      if (url.endsWith("/knowledge")) return json(200, []);
      if (url.endsWith("/tenant")) return json(200, { id: "t1", name: "Panadería Central" });
      if (url.endsWith("/instagram/comments/igc1") && method === "GET") return json(200, detail);
      if (url.endsWith("/instagram/comments/igc1/ai-draft") && method === "POST") {
        detail = {
          ...detail,
          status: "in_review",
          ai_draft_text: "¡Hola Sofía! Escríbenos por DM para confirmar envíos de hoy.",
        };
        return json(200, detail);
      }
      if (url.endsWith("/instagram/comments") || url.includes("/instagram/comments?")) {
        return json(200, [detail]);
      }
      return json(200, {});
    }),
  );

  renderApp("/instagram/comentarios");

  expect(await screen.findByText("@sofia_cliente")).toBeInTheDocument();
  const user = userEvent.setup();

  await user.click(screen.getByRole("button", { name: "Gestionar y responder" }));
  const modal = await screen.findByRole("complementary", { name: /@sofia_cliente/ });

  // Diferencia visual entre respuesta pública y mensaje privado (DM)
  expect(within(modal).getByRole("button", { name: "Respuesta pública (comentario)" })).toBeInTheDocument();
  expect(within(modal).getByRole("button", { name: "Mensaje privado (DM)" })).toBeInTheDocument();

  // Sugerir borrador IA carga el texto para revisión sin publicarlo
  await user.click(within(modal).getByRole("button", { name: "Sugerir borrador IA" }));
  const box = (await within(modal).findByLabelText("Texto de respuesta")) as HTMLTextAreaElement;
  expect(box.value).toContain("Escríbenos por DM");
});
