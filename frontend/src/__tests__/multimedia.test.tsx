import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { storeSession } from "../api/client";
import type { Message, Session } from "../api/types";
import { MessageThread } from "../components/MessageThread";

function message(id: string, fields: Partial<Message>): Message {
  return {
    id, direction: "inbound", sender_type: "contact", sender_name: null,
    content_type: "audio", text: null, transcript: null, status: "received", error: null,
    created_at: "2026-11-16T09:00:00Z", ...fields,
  };
}

function thread(messages: Message[]) {
  return (
    <MessageThread conversationId="c1" list={{
      messages, loading: false, loadingOlder: false, error: null, hasOlder: false,
      loadOlder: async () => {}, reload: async () => {},
    }} />
  );
}

test("muestra los estados y el contenido de un documento con su comentario", async () => {
  const user = userEvent.setup();
  render(thread([
    message("1", { transcription_status: "pending" }),
    message("2", { transcription_status: "processing" }),
    message("3", { transcription_status: "failed" }),
    message("4", {
      content_type: "document", transcription_status: "done",
      transcript: "Pedido 42", text: "Esto es lo que quiero",
    }),
  ]));
  expect(screen.getByText("Procesamiento pendiente")).toBeInTheDocument();
  expect(screen.getByText("Procesando adjunto…")).toBeInTheDocument();
  expect(screen.getByText("No pudimos leer el adjunto")).toBeInTheDocument();
  expect(screen.getByText("Esto es lo que quiero")).toBeInTheDocument();
  await user.click(screen.getByText("Ver contenido extraído"));
  expect(screen.getByText("Pedido 42")).toBeVisible();
});

test("carga el audio con la sesión y libera su URL al salir", async () => {
  const user = userEvent.setup();
  const create = vi.fn(() => "blob:audio");
  const revoke = vi.fn();
  vi.stubGlobal("URL", Object.assign(class extends URL {}, {
    createObjectURL: create, revokeObjectURL: revoke,
  }));
  storeSession({ access_token: "session-test" } as Session);
  const fetch = vi.spyOn(globalThis, "fetch").mockResolvedValue(
    new Response(new Uint8Array([1, 2]), { headers: { "Content-Type": "audio/ogg" } }),
  );
  try {
    const view = render(thread([
      message("1", { transcript: "Dos panes", transcription_status: "done", audio_available: true }),
    ]));
    expect(screen.getByText("Dos panes")).toBeInTheDocument();
    expect(fetch).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Cargar nota de voz" }));
    await waitFor(() => expect(screen.getByLabelText("Nota de voz")).toHaveAttribute("src", "blob:audio"));
    expect(fetch).toHaveBeenCalledWith("/conversations/c1/messages/1/audio", expect.objectContaining({
      headers: expect.any(Headers), credentials: "same-origin",
    }));
    expect(new Headers(fetch.mock.calls[0][1]?.headers).get("Authorization")).toBe("Bearer session-test");
    view.unmount();
    expect(revoke).toHaveBeenCalledWith("blob:audio");
  } finally {
    storeSession(null);
    vi.unstubAllGlobals();
  }
});

test("muestra y amplía una foto privada aunque falle el análisis", async () => {
  const user = userEvent.setup();
  const revoke = vi.fn();
  vi.stubGlobal("URL", Object.assign(class extends URL {}, {
    createObjectURL: vi.fn(() => "blob:photo"), revokeObjectURL: revoke,
  }));
  const fetch = vi.spyOn(globalThis, "fetch").mockResolvedValue(
    new Response(new Uint8Array([1, 2]), { headers: { "Content-Type": "image/png" } }),
  );
  storeSession({ access_token: "session-test" } as Session);
  try {
    const view = render(thread([
      message("1", {
        content_type: "image", transcription_status: "failed", image_available: true, media_error: "openrouter_402",
      }),
    ]));
    await user.click(await screen.findByRole("button", { name: "Ampliar foto del mensaje" }));
    expect(screen.getByRole("dialog", { name: "Foto del mensaje" })).toBeVisible();
    expect(screen.getByAltText("Foto recibida ampliada")).toHaveAttribute("src", "blob:photo");
    expect(screen.getByText(/el proveedor de IA/i)).toBeVisible();
    expect(fetch.mock.calls[0][0]).toBe("/conversations/c1/messages/1/image");
    expect(new Headers(fetch.mock.calls[0][1]?.headers).get("Authorization")).toBe("Bearer session-test");
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    view.unmount();
    expect(revoke).toHaveBeenCalledWith("blob:photo");
  } finally {
    storeSession(null);
    vi.unstubAllGlobals();
    fetch.mockRestore();
  }
});

test("permite reintentar una transcripción sin quitar el acceso al audio", async () => {
  const user = userEvent.setup();
  const fetch = vi.spyOn(globalThis, "fetch").mockResolvedValue(
    new Response(JSON.stringify({ message_id: "1" }), { status: 202 }),
  );
  try {
    render(thread([
      message("1", {
        transcription_status: "failed", audio_available: true,
        media_error: "openrouter_402", media_retry_available: true,
      }),
    ]));
    expect(screen.getByRole("button", { name: "Cargar nota de voz" })).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Reintentar transcripción" }));
    expect(fetch).toHaveBeenCalledWith(
      "/conversations/c1/messages/1/retry-media", expect.objectContaining({ method: "POST" }),
    );
  } finally {
    fetch.mockRestore();
  }
});
