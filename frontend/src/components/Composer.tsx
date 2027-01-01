import { useRef } from "react";
import { Sparkles } from "lucide-react";
import { useReplyDraft } from "./ReplyDrafts";
import type { KeyboardEvent } from "react";

import { LIMITS } from "../api/types";
import { Button } from "./Button";

interface Props {
  id: string;
  prepare?: () => void;
  suggestion?: string;
  clearSuggestion?: () => void;
  // true: el agente IA está atendiendo; contestar lo aparta.
  botActive: boolean;
  onSend: (text: string) => Promise<void>;
}

/**
 * Caja para contestar. Enter envía y Shift+Enter hace un salto de línea. Si el envío falla,
 * el texto se queda para poder reintentar.
 */
export function Composer({ id, prepare, botActive, onSend, suggestion, clearSuggestion }: Props) {
  const { draft: { text, sending: busy }, save } = useReplyDraft(id);
  const input = useRef<HTMLTextAreaElement>(null);
  const setText = (text: string) => save({text, sending: false});
  const clean = text.trim();
  const over = text.length > LIMITS.reply;
  const canSend = clean.length > 0 && !over && !busy;

  async function send() {
    if (!canSend) return;
    save({ text, sending: true });
    try {
      await onSend(clean);
      setText("");
    } catch {
      // Quien llama ya avisó el error; el texto se queda.
      setText(text);
    }
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void send();
    }
  }

  return (
    <form
      className="composer"
      onSubmit={(e) => {
        e.preventDefault();
        void send();
      }}
    >
      {suggestion && (
        <div className="draft-preview" aria-live="polite">
          <strong>Borrador IA</strong>
          <p>{suggestion}</p>
          <Button
            small
            disabled={busy}
            onClick={() => {
              setText(text ? text + "\n" + suggestion : suggestion);
              input.current?.focus();
              clearSuggestion?.();
            }}
          >
            Insertar
          </Button>
          <Button small variant="ghost" onClick={clearSuggestion}>
            Descartar
          </Button>
        </div>
      )}
      <div className="reply-tools">
        {prepare && !suggestion && <button className="reply-assist" type="button" onClick={prepare} disabled={busy}><Sparkles size={16}/>Borrador con IA</button>}
        {botActive && (
          <p className="composer-note">Al contestar tú, el agente IA deja de responder en esta conversación.</p>
        )}
      </div>
      <div className="composer-row">
        <textarea
          ref={input}
          readOnly={busy}
          aria-invalid={over || undefined}
          className="input textarea composer-input"
          aria-label="Escribe tu respuesta"
          placeholder="Escribe tu respuesta…"
          rows={2}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={onKeyDown}
        />
        <Button type="submit" icon="send" disabled={!canSend} busy={busy}>
          Enviar
        </Button>
      </div>
      <div className="composer-foot">
        <span>{text ? "Borrador en esta sesión" : "Enter envía · Shift + Enter, salto de línea"}</span>
        {text.length > LIMITS.reply - 500 && (
          <span className={over ? "field-count field-count-over" : "field-count"}>
            {text.length.toLocaleString("es")} / {LIMITS.reply.toLocaleString("es")}
          </span>
        )}
      </div>
    </form>
  );
}
