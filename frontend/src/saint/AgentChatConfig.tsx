/**
 * Configuración conversacional del Agente IA (/agente/personalidad).
 *
 * Misma experiencia limpia de Saint Agent (escritorio estilo ChatGPT/Gemini y móvil
 * tipo mensajería), conectada directamente a agentApi.get, agentApi.update y AgentSimulator.
 */
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import type { FormEvent } from "react";

import { makeAgentApi } from "../api/agent";
import { useProfileApi } from "../api/profileScope";
import type { Agent, AgentTone } from "../api/types";
import { AgentSimulator } from "../components/AgentSimulator";
import { Spinner } from "../components/Feedback";
import { Icon } from "../components/Icon";
import type { IconName } from "../components/Icon";
import { useToast } from "../components/Toast";
import { useDashboardRefresh } from "../layout/dashboard";
import { errorText } from "../lib/useResource";
import "./saint.css";

type AgentStep =
  | "menu"
  | "name"
  | "tone"
  | "emojis"
  | "instructions"
  | "rules"
  | "handoff"
  | "confirm";

interface QuickOption {
  id: string;
  label: string;
  value: string;
  icon?: IconName;
}

interface ChatMessage {
  id: string;
  sender: "bot" | "user";
  text: string;
  time: string;
  options?: QuickOption[];
}

interface AgentDraft {
  name: string;
  tone: AgentTone;
  use_emojis: boolean;
  instructions: string;
  rules: string;
  handoff_instructions: string;
}

const TONE_OPTIONS: QuickOption[] = [
  { id: "t-amigable", label: "Amigable", value: "amigable", icon: "sparkles" },
  { id: "t-profesional", label: "Profesional", value: "profesional", icon: "briefcase" },
  { id: "t-directo", label: "Directo", value: "directo", icon: "send" },
  { id: "t-formal", label: "Formal", value: "formal", icon: "shield" },
  { id: "t-entusiasta", label: "Entusiasta", value: "entusiasta", icon: "wand" },
];

const TONE_LABELS: Record<AgentTone, string> = {
  amigable: "Amigable",
  profesional: "Profesional",
  directo: "Directo",
  formal: "Formal",
  entusiasta: "Entusiasta",
};

function formatTime(): string {
  return new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function detectTone(text: string): AgentTone | null {
  const l = text.toLowerCase();
  if (l.includes("amig") || l.includes("cercan") || l.includes("cálid") || l.includes("calid")) return "amigable";
  if (l.includes("profes")) return "profesional";
  if (l.includes("direct") || l.includes("breve") || l.includes("concis")) return "directo";
  if (l.includes("formal") || l.includes("serio")) return "formal";
  if (l.includes("entusiast") || l.includes("alegre") || l.includes("dinám")) return "entusiasta";
  return null;
}

function SaintAvatar({ size }: { size: "lg" | "sm" }) {
  return (
    <span className={`Saint-avatar Saint-avatar-${size}`} aria-hidden="true">
      <img src="/favicon.png" alt="" />
      {size === "lg" && <span className="Saint-online-badge" />}
    </span>
  );
}

export function AgentChatConfig() {
  const agentApi = useProfileApi(makeAgentApi);
  const toast = useToast();
  const refreshDashboard = useDashboardRefresh();

  const [agent, setAgent] = useState<Agent | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [draft, setDraft] = useState<AgentDraft>({
    name: "",
    tone: "amigable",
    use_emojis: true,
    instructions: "",
    rules: "",
    handoff_instructions: "",
  });

  const [step, setStep] = useState<AgentStep>("menu");
  const [fullFlow, setFullFlow] = useState(false);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [typing, setTyping] = useState(false);
  const [saving, setSaving] = useState(false);
  const [params, setParams] = useSearchParams();
  const [simOpen, setSimOpen] = useState(params.get("prueba") === "1");

  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    agentApi
      .get()
      .then((data) => {
        if (!alive) return;
        setAgent(data);
        setDraft({
          name: data.name,
          tone: data.tone ?? "amigable",
          use_emojis: data.use_emojis ?? true,
          instructions: data.instructions,
          rules: data.rules ?? "",
          handoff_instructions: data.handoff_instructions ?? "",
        });
        const t = formatTime();
        setMessages([
          {
            id: "a-1",
            sender: "bot",
            text: `¡Hola! Soy Saint Agent. Tu agente actual se llama "${data.name}" (versión v${data.version}).`,
            time: t,
          },
          {
            id: "a-2",
            sender: "bot",
            text: "¿Qué te gustaría configurar hoy? Puedes elegir una opción o escribirme directamente.",
            options: menuOptions(data.can_edit),
            time: t,
          },
        ]);
      })
      .catch((err) => alive && setLoadError(errorText(err)))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, typing]);

  function menuOptions(canEdit: boolean): QuickOption[] {
    if (!canEdit) {
      return [
        { id: "m-view", label: "Ver configuración actual", value: "__VIEW_CONFIG__", icon: "eye" },
        { id: "m-sim", label: "Probar agente ahora", value: "__SIM__", icon: "bot" },
      ];
    }
    return [
      { id: "m-view", label: "Ver configuración actual", value: "__VIEW_CONFIG__", icon: "eye" },
      { id: "m-all", label: "Configurar todo paso a paso", value: "__FULL__", icon: "sparkles" },
      { id: "m-name", label: "Cambiar nombre", value: "__STEP_NAME__", icon: "edit" },
      { id: "m-tone", label: "Tono y emojis", value: "__STEP_TONE__", icon: "sliders" },
      { id: "m-inst", label: "Instrucciones y reglas", value: "__STEP_INST__", icon: "fileText" },
      { id: "m-handoff", label: "Paso a humano", value: "__STEP_HANDOFF__", icon: "userCheck" },
      { id: "m-sim", label: "Probar agente", value: "__SIM__", icon: "bot" },
    ];
  }

  function currentConfigSummary(a: Agent): string {
    const tone = TONE_LABELS[a.tone ?? "amigable"];
    const emojis = a.use_emojis === false ? "Desactivados" : "Activados";
    return [
      `Esta es la configuración actual de "${a.name}" (versión v${a.version}):`,
      `• Nombre: ${a.name}`,
      `• Tono: ${tone}`,
      `• Emojis: ${emojis}`,
      `• Instrucciones:\n${a.instructions || "Sin instrucciones"}`,
      `• Reglas y límites:\n${a.rules?.trim() || "Sin reglas adicionales"}`,
      `• Paso a humano:\n${a.handoff_instructions?.trim() || "Comportamiento por defecto"}`,
    ].join("\n\n");
  }

  function replyAsAgent(text: string, options?: QuickOption[], delayMs = 360) {
    setTyping(true);
    window.setTimeout(() => {
      setTyping(false);
      setMessages((prev) => [
        ...prev,
        { id: `b-${Date.now()}-${Math.random()}`, sender: "bot", text, options, time: formatTime() },
      ]);
      inputRef.current?.focus();
    }, delayMs);
  }

  function askStep(target: AgentStep, current: AgentDraft) {
    setStep(target);
    if (target === "name") {
      replyAsAgent(`¿Cómo quieres que se llame tu agente al presentarse con tus clientes?`, [
        { id: "keep-name", label: `Mantener "${current.name}"`, value: "__KEEP__" },
      ]);
      return;
    }
    if (target === "tone") {
      replyAsAgent(
        `¿Con qué tono debe responder ${current.name}? (Actual: ${TONE_LABELS[current.tone]})`,
        TONE_OPTIONS,
      );
      return;
    }
    if (target === "emojis") {
      replyAsAgent(`¿Quieres que ${current.name} use emojis en sus mensajes?`, [
        { id: "em-yes", label: "Sí, usar emojis", value: "__EMOJI_YES__", icon: "check" },
        { id: "em-no", label: "No, solo texto", value: "__EMOJI_NO__", icon: "close" },
      ]);
      return;
    }
    if (target === "instructions") {
      replyAsAgent(
        `Cuéntame cómo debe atender ${current.name} a tus clientes (saludo, qué información priorizar y cómo ayudar).`,
        [{ id: "keep-inst", label: "Mantener instrucciones actuales", value: "__KEEP__" }],
      );
      return;
    }
    if (target === "rules") {
      replyAsAgent(
        `¿Hay alguna regla estricta o algo que ${current.name} nunca deba hacer o prometer?`,
        [
          { id: "keep-rules", label: current.rules ? "Mantener reglas actuales" : "Sin reglas adicionales", value: "__KEEP__" },
        ],
      );
      return;
    }
    if (target === "handoff") {
      replyAsAgent(
        `¿En qué situaciones debe ${current.name} pasar la conversación a una persona de tu equipo?`,
        [
          { id: "ho-1", label: "Si piden hablar con un humano o factura", value: "Pasar a un humano si el cliente pide hablar con una persona, solicita factura o tiene un reclamo." },
          { id: "ho-2", label: "Cuando haya pagos o casos complejos", value: "Escalar a un humano cuando haya confirmaciones de pago, devoluciones o consultas complejas." },
          { id: "keep-ho", label: "Mantener configuración actual", value: "__KEEP__" },
        ],
      );
      return;
    }
    if (target === "confirm") {
      const summary = [
        `Listo, así quedaría **${current.name}**:`,
        `• Tono: ${TONE_LABELS[current.tone]}`,
        `• Emojis: ${current.use_emojis ? "Activados" : "Desactivados"}`,
        `• Instrucciones: ${current.instructions.slice(0, 140)}${current.instructions.length > 140 ? "…" : ""}`,
        current.rules ? `• Reglas: ${current.rules.slice(0, 120)}${current.rules.length > 120 ? "…" : ""}` : null,
        current.handoff_instructions
          ? `• Paso a humano: ${current.handoff_instructions.slice(0, 120)}${current.handoff_instructions.length > 120 ? "…" : ""}`
          : null,
        `\n¿Guardamos esta nueva versión?`,
      ]
        .filter(Boolean)
        .join("\n");
      replyAsAgent(summary, [
        { id: "save-ok", label: "Sí, guardar cambios", value: "__SAVE__", icon: "check" },
        { id: "edit-more", label: "Ajustar otro campo", value: "__MENU__", icon: "edit" },
      ]);
    }
  }

  async function saveDraft(toSave: AgentDraft) {
    if (!agent?.can_edit) return;
    setSaving(true);
    setTyping(true);
    try {
      const updated = await agentApi.update({
        name: toSave.name.trim() || agent.name,
        tone: toSave.tone,
        use_emojis: toSave.use_emojis,
        instructions: toSave.instructions.trim() || agent.instructions,
        rules: toSave.rules.trim(),
        handoff_instructions: toSave.handoff_instructions.trim(),
      });
      setAgent(updated);
      refreshDashboard(["agent"]);
      toast.show(`Agente actualizado (versión v${updated.version})`);
      setTyping(false);
      setStep("menu");
      setFullFlow(false);
      setMessages((prev) => [
        ...prev,
        {
          id: `b-saved-${Date.now()}`,
          sender: "bot",
          text: `¡Listo! Guardé los cambios en "${updated.name}" (ahora en versión v${updated.version}). ¿Quieres probar cómo responde ahora o ajustar algo más?`,
          options: [
            { id: "after-sim", label: "Probar agente ahora", value: "__SIM__", icon: "bot" },
            ...menuOptions(updated.can_edit).filter((o) => o.id !== "m-sim"),
          ],
          time: formatTime(),
        },
      ]);
    } catch (err) {
      setTyping(false);
      replyAsAgent(
        `No pude guardar los cambios: ${errorText(err)}. ¿Intentamos guardar de nuevo?`,
        [{ id: "retry-save", label: "Reintentar guardado", value: "__SAVE__", icon: "refresh" }],
      );
    } finally {
      setSaving(false);
    }
  }

  function handleUserAction(rawValue: string, displayLabel?: string) {
    if (typing || saving || !agent) return;

    if (rawValue === "__SIM__") {
      setSimOpen(true);
      return;
    }

    const shown = (displayLabel || rawValue).trim();
    if (!shown) return;

    setMessages((prev) => [
      ...prev.map((m) => (m.options ? { ...m, options: undefined } : m)),
      { id: `u-${Date.now()}`, sender: "user", text: shown, time: formatTime() },
    ]);

    if (
      rawValue === "__VIEW_CONFIG__" ||
      (step === "menu" && /\b(ver|mostrar|resumen|actual|configuraci[oó]n actual|qu[eé] tiene)\b/i.test(rawValue))
    ) {
      setStep("menu");
      setFullFlow(false);
      replyAsAgent(
        currentConfigSummary(agent),
        menuOptions(agent.can_edit).filter((o) => o.id !== "m-view"),
      );
      return;
    }

    if (!agent.can_edit) {
      replyAsAgent(
        "Tu rol actual solo permite ver y probar el agente. Si quieres, abre el simulador para conversar con él.",
        [{ id: "only-sim", label: "Probar agente", value: "__SIM__", icon: "bot" }],
      );
      return;
    }

    // Acciones globales desde menú o confirmación
    if (rawValue === "__FULL__") {
      setFullFlow(true);
      askStep("name", draft);
      return;
    }
    if (rawValue === "__STEP_NAME__") {
      setFullFlow(false);
      askStep("name", draft);
      return;
    }
    if (rawValue === "__STEP_TONE__") {
      setFullFlow(false);
      askStep("tone", draft);
      return;
    }
    if (rawValue === "__STEP_INST__") {
      setFullFlow(false);
      askStep("instructions", draft);
      return;
    }
    if (rawValue === "__STEP_HANDOFF__") {
      setFullFlow(false);
      askStep("handoff", draft);
      return;
    }
    if (rawValue === "__MENU__") {
      setStep("menu");
      setFullFlow(false);
      replyAsAgent("¿Qué parte del agente te gustaría ajustar?", menuOptions(agent.can_edit));
      return;
    }
    if (
      rawValue === "__SAVE__" ||
      (step === "confirm" && /^(s[ií]|si|ok|guardar|confirmar|perfecto|listo)/i.test(rawValue.trim()))
    ) {
      void saveDraft(draft);
      return;
    }

    // Intenciones escritas libremente desde el menú principal
    if (step === "menu") {
      const lower = rawValue.toLowerCase();
      if (lower.includes("probar") || lower.includes("simul")) {
        setSimOpen(true);
        replyAsAgent("Abrí el simulador para que pruebes tu agente en vivo.", menuOptions(agent.can_edit));
        return;
      }
      if (lower.includes("nombre")) {
        setFullFlow(false);
        askStep("name", draft);
        return;
      }
      if (lower.includes("tono") || lower.includes("emoji")) {
        setFullFlow(false);
        askStep("tone", draft);
        return;
      }
      if (lower.includes("regla")) {
        setFullFlow(false);
        askStep("rules", draft);
        return;
      }
      if (lower.includes("humano") || lower.includes("escalar") || lower.includes("pasar")) {
        setFullFlow(false);
        askStep("handoff", draft);
        return;
      }
      if (lower.includes("todo") || lower.includes("paso a paso") || lower.includes("empezar")) {
        setFullFlow(true);
        askStep("name", draft);
        return;
      }
      // Si escribe una instrucción directa en el menú, la agregamos a las instrucciones y pedimos confirmación.
      const next: AgentDraft = {
        ...draft,
        instructions: `${draft.instructions.trim()}\n- ${rawValue.trim()}`.trim(),
      };
      setDraft(next);
      askStep("confirm", next);
      return;
    }

    const next: AgentDraft = { ...draft };

    if (step === "name") {
      if (rawValue !== "__KEEP__") {
        const clean = rawValue.replace(/^(que se llame|llámalo|llamalo|nombre:?)\s+/i, "").trim().slice(0, 80);
        if (clean.length < 2) {
          replyAsAgent("Dime un nombre de al menos 2 letras para tu agente.");
          return;
        }
        next.name = clean;
      }
      setDraft(next);
      askStep(fullFlow ? "tone" : "confirm", next);
      return;
    }

    if (step === "tone") {
      const detected = detectTone(rawValue);
      if (!detected) {
        replyAsAgent("Elige uno de estos tonos para tu agente:", TONE_OPTIONS);
        return;
      }
      next.tone = detected;
      setDraft(next);
      askStep("emojis", next);
      return;
    }

    if (step === "emojis") {
      const yes =
        rawValue === "__EMOJI_YES__" || /^(s[ií]|si|claro|ok|usar|activar)/i.test(rawValue.trim());
      next.use_emojis = yes;
      setDraft(next);
      askStep(fullFlow ? "instructions" : "confirm", next);
      return;
    }

    if (step === "instructions") {
      if (rawValue !== "__KEEP__") {
        if (rawValue.trim().length < 10) {
          replyAsAgent("Cuéntame un poquito más de detalle (al menos una frase) sobre cómo debe atender tu agente.");
          return;
        }
        next.instructions = rawValue.trim();
      }
      setDraft(next);
      askStep("rules", next);
      return;
    }

    if (step === "rules") {
      if (rawValue !== "__KEEP__") {
        next.rules = /^(ninguna|no|sin reglas)$/i.test(rawValue.trim()) ? "" : rawValue.trim();
      }
      setDraft(next);
      askStep(fullFlow ? "handoff" : "confirm", next);
      return;
    }

    if (step === "handoff") {
      if (rawValue !== "__KEEP__") {
        next.handoff_instructions = rawValue.trim();
      }
      setDraft(next);
      askStep("confirm", next);
      return;
    }

    if (step === "confirm") {
      replyAsAgent("¿Quieres guardar estos cambios o ajustar algún otro campo?", [
        { id: "save-ok2", label: "Sí, guardar cambios", value: "__SAVE__", icon: "check" },
        { id: "edit-more2", label: "Ajustar otro campo", value: "__MENU__", icon: "edit" },
      ]);
    }
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    const text = input.trim();
    if (!text) return;
    setInput("");
    handleUserAction(text);
  }

  if (loading) {
    return (
      <main className="page">
        <div className="center-box">
          <Spinner label="Cargando tu agente" size={28} />
        </div>
      </main>
    );
  }

  if (loadError || !agent) {
    return (
      <main className="page">
        <p className="muted">{loadError || "No pudimos cargar el agente."}</p>
      </main>
    );
  }

  const hasStarted = messages.some((m) => m.sender === "user");

  return (
    <div
      className={
        hasStarted
          ? "Saint-page Saint-embedded Saint-started"
          : "Saint-page Saint-embedded Saint-idle"
      }
    >
      <main className="Saint-card" aria-label="Configuración conversacional del agente">
        <div className="Saint-head">
          <div className="Saint-head-profile">
            <SaintAvatar size="lg" />
            <div>
              <h1 className="Saint-head-title">Saint Agent</h1>
              <span className="Saint-head-status">
                <span className="Saint-head-dot" />
                {typing || saving ? "Escribiendo…" : `Configurando · ${agent.name} (v${agent.version})`}
              </span>
            </div>
          </div>
          <div className="Saint-head-mobile-actions">
            <button type="button" className="Saint-head-pill" onClick={() => setSimOpen(true)}>
              Probar
            </button>
          </div>
        </div>

        {/* Pantalla de bienvenida minimalista en escritorio antes de iniciar el chat */}
        {!hasStarted && (
          <section className="Saint-welcome" aria-label="Configurar agente con Saint Agent">
            <SaintAvatar size="lg" />
            <h1 className="Saint-welcome-title">¡Hola! Soy Saint Agent. ¿Configuramos tu agente?</h1>
            <p className="Saint-welcome-sub">
              Tu agente actual se llama <strong>{agent.name}</strong> (versión v{agent.version}). Elige qué quieres
              ajustar o escríbeme directamente cómo deseas que atienda a tus clientes.
            </p>
            <div className="Saint-options" style={{ justifyContent: "center", marginTop: 6 }}>
              {menuOptions(agent.can_edit).map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  className="Saint-option-btn"
                  onClick={() => handleUserAction(opt.value, opt.label)}
                >
                  {opt.icon && <Icon name={opt.icon} size={16} />}
                  <span>{opt.label}</span>
                </button>
              ))}
            </div>
          </section>
        )}

        <div className="Saint-stream" role="log" aria-live="polite">
          <div className="Saint-stream-inner">
            <span className="Saint-day-pill">Hoy</span>

            {messages.map((m) => (
              <div key={m.id} className={m.sender === "user" ? "Saint-row Saint-row-user" : "Saint-row Saint-row-bot"}>
                {m.sender === "bot" ? (
                  <>
                    <SaintAvatar size="sm" />
                    <div className="Saint-msg-col">
                      <div className="Saint-bubble Saint-bubble-bot">
                        <div>{m.text}</div>
                        <span className="Saint-time">{m.time}</span>
                      </div>

                      {m.options && m.options.length > 0 && (
                        <div className="Saint-options" role="group" aria-label="Opciones rápidas">
                          {m.options.map((opt) => (
                            <button
                              key={opt.id}
                              type="button"
                              className="Saint-option-btn"
                              disabled={typing || saving}
                              onClick={() => handleUserAction(opt.value, opt.label)}
                            >
                              {opt.icon && <Icon name={opt.icon} size={16} />}
                              <span>{opt.label}</span>
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  </>
                ) : (
                  <div className="Saint-bubble Saint-bubble-user">
                    <span>{m.text}</span>
                    <span className="Saint-time">
                      {m.time}
                      <span aria-hidden="true">✓✓</span>
                    </span>
                  </div>
                )}
              </div>
            ))}

            {typing && (
              <div className="Saint-row Saint-row-bot" aria-label="Saint Agent está escribiendo">
                <SaintAvatar size="sm" />
                <div className="Saint-bubble Saint-bubble-bot Saint-typing">
                  <span />
                  <span />
                  <span />
                </div>
              </div>
            )}
            <div ref={endRef} />
          </div>
        </div>

        <div className="Saint-composer-shell">
          <form className="Saint-composer" onSubmit={handleSubmit}>
            <div className="Saint-input-wrap">
              <input
                ref={inputRef}
                type="text"
                className="Saint-input"
                placeholder="Escribe qué quieres cambiar en tu agente..."
                value={input}
                disabled={typing || saving}
                onChange={(e) => setInput(e.target.value)}
                aria-label="Escribe qué quieres cambiar en tu agente"
              />
            </div>
            <button
              type="submit"
              className="Saint-send"
              disabled={typing || saving || !input.trim()}
              aria-label="Enviar mensaje"
            >
              {saving ? <Icon name="spinner" size={18} className="spin" /> : <Icon name="send" size={18} />}
            </button>
          </form>
        </div>
      </main>

      <AgentSimulator open={simOpen} agentName={agent.name} onClose={() => { setSimOpen(false); if (params.has("prueba")) { const next = new URLSearchParams(params); next.delete("prueba"); setParams(next, { replace: true }); } }} />
    </div>
  );
}
