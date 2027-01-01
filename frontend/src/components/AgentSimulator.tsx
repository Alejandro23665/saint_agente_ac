import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";

import { makeAgentApi } from "../api/agent";
import { useProfileApi } from "../api/profileScope";
import type { SimulateMessage } from "../api/types";
import { errorText } from "../lib/useResource";
import { Alert } from "./Alert";
import { Button } from "./Button";
import { Icon } from "./Icon";
import { Modal } from "./Modal";

interface SimEntry extends SimulateMessage {
  handoff?: boolean;
  handoffNote?: string | null;
  sourcesUsed?: number;
}

/**
 * Simulador en vivo del agente IA. Usa la configuración guardada, el perfil del negocio
 * y la base de conocimiento real sin crear conversaciones ni esperar el debounce de 15 s.
 */
export function AgentSimulator({
  open,
  agentName,
  onClose,
}: {
  open: boolean;
  agentName: string;
  onClose: () => void;
}) {
  const agentApi = useProfileApi(makeAgentApi);
  const [entries, setEntries] = useState<SimEntry[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [entries, busy]);

  async function send(e: FormEvent) {
    e.preventDefault();
    const text = draft.trim();
    if (!text || busy) return;

    const nextEntries: SimEntry[] = [...entries, { role: "user", content: text }];
    setEntries(nextEntries);
    setDraft("");
    setError(null);
    setBusy(true);

    try {
      const payload: SimulateMessage[] = nextEntries.slice(-20).map((m) => ({
        role: m.role,
        content: m.content,
      }));
      const res = await agentApi.simulate(payload);
      setEntries((prev) => [
        ...prev,
        {
          role: "assistant",
          content: res.reply,
          handoff: res.handoff,
          handoffNote: res.handoff_note,
          sourcesUsed: res.sources_used,
        },
      ]);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  if (!open) return null;

  return (
    <Modal title={`Probar a ${agentName || "tu agente"}`} onClose={onClose}>
      <div className="stack">
        <p className="muted" style={{ margin: 0 }}>
          Escribe como si fueras un cliente. El simulador usa tu configuración guardada, los datos del negocio y tu
          base de conocimiento, sin afectar conversaciones reales.
        </p>

        {error && (
          <Alert kind="error" title="No se pudo obtener respuesta">
            {error}
          </Alert>
        )}

        <div className="sim-thread" role="log" aria-live="polite" aria-label="Mensajes de prueba">
          {entries.length === 0 ? (
            <div className="sim-empty">
              <Icon name="bot" size={24} />
              <span>Envía un mensaje para ver cómo responde tu agente.</span>
            </div>
          ) : (
            entries.map((entry, idx) => (
              <div
                key={idx}
                className={entry.role === "user" ? "sim-bubble sim-bubble-user" : "sim-bubble sim-bubble-bot"}
              >
                <p>{entry.content}</p>
                {entry.role === "assistant" && (entry.handoff || (entry.sourcesUsed ?? 0) > 0) && (
                  <div className="sim-meta">
                    {(entry.sourcesUsed ?? 0) > 0 && (
                      <span className="pill pill-ice">
                        {entry.sourcesUsed} {entry.sourcesUsed === 1 ? "fuente usada" : "fuentes usadas"}
                      </span>
                    )}
                    {entry.handoff && (
                      <span className="pill pill-warn">
                        Deriva a persona{entry.handoffNote ? `: ${entry.handoffNote}` : ""}
                      </span>
                    )}
                  </div>
                )}
              </div>
            ))
          )}
          {busy && (
            <div className="sim-bubble sim-bubble-bot sim-typing">
              <span>Escribiendo…</span>
            </div>
          )}
          <div ref={bottomRef} />
        </div>

        <form className="sim-form" onSubmit={(e) => void send(e)}>
          <input
            type="text"
            className="input"
            placeholder="Ej. ¿Cuál es su horario y métodos de pago?"
            value={draft}
            maxLength={2000}
            disabled={busy}
            onChange={(e) => setDraft(e.target.value)}
            aria-label="Mensaje de prueba"
          />
          <Button type="submit" busy={busy} disabled={!draft.trim()}>
            Enviar
          </Button>
        </form>

        <div className="row row-between">
          <Button
            variant="ghost"
            small
            disabled={entries.length === 0 || busy}
            onClick={() => {
              setEntries([]);
              setError(null);
            }}
          >
            Limpiar prueba
          </Button>
          <Button variant="secondary" small onClick={onClose}>
            Cerrar
          </Button>
        </div>
      </div>
    </Modal>
  );
}
