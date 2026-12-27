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
