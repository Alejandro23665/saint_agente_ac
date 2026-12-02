import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";

import { App } from "../App";
import { SessionProvider } from "../auth/session";
import { ToastProvider } from "../components/Toast";

const TOKEN = "token-de-registro-largo-123456";

afterEach(() => {
  vi.restoreAllMocks();
});

interface World {
  previewStatus: number;
  accountStatus: number;
  calls: { method: string; url: string; body: Record<string, unknown> | undefined }[];
}

function json(status: number, body: unknown): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function tenant() {
  return { id: "t1", name: "Sabor de Casa", slug: "sabor-de-casa", role: "owner" };
}

function fakeApi(w: World) {
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : undefined;
    w.calls.push({ method, url, body });

    if (url === "/auth/refresh") return json(401, { detail: "sin sesión" });
    if (url === "/auth/registration/preview") {
      return w.previewStatus === 200 ? json(200, { plan: null }) : json(w.previewStatus, { detail: "no" });
    }
    if (url === "/auth/registration/account") {
      if (w.accountStatus !== 200) return json(w.accountStatus, { detail: "Ese correo ya existe." });
      return json(200, {
        access_token: "pase-cuenta",
        expires_at: new Date(Date.now() + 900_000).toISOString(),
        user: { id: "u1", email: "ana@negocio.com", full_name: "Ana", is_platform_admin: false },
        tenants: [],
        active_tenant: null,
      });
    }
    if (url === "/registration/business") {
      return json(200, {
        access_token: "pase-negocio",
        expires_at: new Date(Date.now() + 900_000).toISOString(),
        user: { id: "u1", email: "ana@negocio.com", full_name: "Ana", is_platform_admin: false },
        tenants: [tenant()],
        active_tenant: tenant(),
      });
    }
    if (url.startsWith("/registration/business/")) return json(204, null);
    if (url === "/agent") return json(200, { name: "Atención", instructions: "Eres el asistente.", model: "m", version: 1, updated_at: new Date().toISOString(), can_edit: true });
    if (url === "/events") return new Response(null, { status: 503 });
    if (url.startsWith("/conversations/counts")) return json(200, { open: 0, waiting: 0, human: 0, mine: 0 });
    if (url.startsWith("/numbers")) return json(200, []);
    if (url === "/knowledge") return json(200, []);
    if (url.startsWith("/hours")) return json(200, { days: {}, after_hours_message: null, timezone: "America/Caracas", open_now: true, can_edit: true });
    return json(200, {});
  });
}

function renderApp(path: string) {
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

async function fillAccount(user: ReturnType<typeof userEvent.setup>) {
  await screen.findByRole("heading", { name: "Crea tu cuenta" });
  await user.type(screen.getByLabelText("Tu nombre"), "Ana Dueña");
  await user.type(screen.getByLabelText("Correo electrónico"), "ana@negocio.com");
  await user.type(screen.getByLabelText("Contraseña"), "clave-segura-123");
  await user.type(screen.getByLabelText("Confirma la contraseña"), "clave-segura-123");
  await user.click(screen.getByRole("checkbox", { name: /Acepto los/ }));
  await user.click(screen.getByRole("button", { name: "Crear cuenta" }));
}

test("la cuenta se crea y sigue con los pasos del negocio", async () => {
  const w: World = { previewStatus: 200, accountStatus: 200, calls: [] };
  fakeApi(w);
  const user = userEvent.setup();
  renderApp(`/registro#${TOKEN}`);

  await fillAccount(user);

  // Se creó la cuenta (sin negocio) y se entró al asistente.
  await waitFor(() => expect(w.calls.some((c) => c.url === "/auth/registration/account")).toBe(true));
  const account = w.calls.find((c) => c.url === "/auth/registration/account")!;
  expect(account.body).toMatchObject({ token: TOKEN, email: "ana@negocio.com", full_name: "Ana Dueña" });

  // Paso 1: Tu negocio.
  await screen.findByRole("heading", { name: "Tu negocio" });
  await user.type(screen.getByLabelText("Nombre comercial"), "Sabor de Casa");
  await user.click(screen.getByRole("button", { name: "Guardar y continuar" }));

  await waitFor(() => expect(w.calls.some((c) => c.url === "/registration/business")).toBe(true));
  const business = w.calls.find((c) => c.url === "/registration/business")!;
  expect(business.body).toMatchObject({ business_name: "Sabor de Casa" });
});

test("valida el correo y la contraseña antes de crear la cuenta", async () => {
  const w: World = { previewStatus: 200, accountStatus: 200, calls: [] };
  fakeApi(w);
  const user = userEvent.setup();
  renderApp(`/registro#${TOKEN}`);

  await screen.findByRole("heading", { name: "Crea tu cuenta" });
  await user.type(screen.getByLabelText("Correo electrónico"), "no-es-correo");
  await user.click(screen.getByRole("button", { name: "Crear cuenta" }));
  expect(await screen.findByText("Escribe un correo completo.")).toBeInTheDocument();
  expect(w.calls.some((c) => c.url === "/auth/registration/account")).toBe(false);
});

test("si el correo ya existe, manda a iniciar sesión", async () => {
  const w: World = { previewStatus: 200, accountStatus: 409, calls: [] };
  fakeApi(w);
  const user = userEvent.setup();
  renderApp(`/registro#${TOKEN}`);

  await fillAccount(user);
  expect(await screen.findByText("Ya tienes una cuenta")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Iniciar sesión" })).toHaveAttribute("href", "/iniciar-sesion");
});

test("un enlace que no sirve lo avisa, pero deja crear la cuenta", async () => {
  const w: World = { previewStatus: 404, accountStatus: 200, calls: [] };
  fakeApi(w);
  renderApp(`/registro#${TOKEN}`);
  expect(await screen.findByText("El enlace ya no sirve")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Crea tu cuenta" })).toBeInTheDocument();
});
