/**
 * Configuración rápida con Saint Agent: /configurar.
 *
 * Modalidad 100% conversacional con continuidad inmediata (Opción 1):
 *   Fase A: Configura el negocio (nombre, sector, descripción, ubicación, horarios, contacto, canales).
 *   Fase B (opcional, en el mismo hilo): Deja listo el agente IA en 3 micro-pasos:
 *     1. Identidad del agente (nombre, tono y paso a humano → PATCH /agent)
 *     2. Primer conocimiento (subir PDF/imagen/texto o escribir → POST /knowledge)
 *     3. Canales (WhatsApp / Instagram) + Prueba en vivo en el simulador.
 */
import { useEffect, useRef, useState } from "react";
import type { ChangeEvent, FormEvent } from "react";
import { useNavigate } from "react-router-dom";

import { agentApi } from "../api/agent";
import { knowledgeApi } from "../api/knowledge";
import { registrationApi } from "../api/register";
import type { AgentTone } from "../api/types";
import { useAuth } from "../auth/session";
import { endSetup, markPanelTourPending, saveSetupStep } from "../auth/setupProgress";
import { AgentSimulator } from "../components/AgentSimulator";
import { Icon } from "../components/Icon";
import { errorText } from "../lib/useResource";
import {
  cleanBusinessName,
  detectCity,
  detectCorrectionField,
  detectSector,
  geocodeLocation,
  INITIAL_PROFILE,
  isSkipIntent,
  nextMissingField,
  parseHoursFromText,
  questionFor,
} from "./engine";
import type { QuickOption, SaintField, SaintProfile } from "./engine";
import "./saint.css";

type AgentStage =
  | "none"
  | "offer"
  | "agent_name"
  | "agent_tone"
  | "agent_handoff"
  | "agent_knowledge"
  | "agent_ready";

interface Message {
  id: string;
  sender: "bot" | "user";
  text: string;
  time: string;
  options?: QuickOption[];
}

const TONE_OPTIONS: QuickOption[] = [
  { id: "ag-amigable", label: "Amigable", value: "amigable", icon: "sparkles" },
  { id: "ag-profesional", label: "Profesional", value: "profesional", icon: "briefcase" },
  { id: "ag-directo", label: "Directo", value: "directo", icon: "send" },
  { id: "ag-formal", label: "Formal", value: "formal", icon: "shield" },
  { id: "ag-entusiasta", label: "Entusiasta", value: "entusiasta", icon: "wand" },
];

const TONE_LABELS: Record<AgentTone, string> = {
  amigable: "Amigable",
  profesional: "Profesional",
  directo: "Directo",
  formal: "Formal",
  entusiasta: "Entusiasta",
};

function detectTone(text: string): AgentTone | null {
  const l = text.toLowerCase();
  if (l.includes("amig") || l.includes("cercan") || l.includes("cálid") || l.includes("calid")) return "amigable";
  if (l.includes("profes")) return "profesional";
  if (l.includes("direct") || l.includes("breve") || l.includes("concis")) return "directo";
  if (l.includes("formal") || l.includes("serio")) return "formal";
  if (l.includes("entusiast") || l.includes("alegre")) return "entusiasta";
  return null;
}

function formatTime(): string {
  return new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function SaintAvatar({ size }: { size: "lg" | "sm" }) {
  return (
    <span className={`Saint-avatar Saint-avatar-${size}`} aria-hidden="true">
      <img src="/favicon.png" alt="" />
      {size === "lg" && <span className="Saint-online-badge" />}
    </span>
  );
}

export function SaintOnboarding() {
  const navigate = useNavigate();
  const { session, createBusiness, logout } = useAuth();

  const [profile, setProfile] = useState<SaintProfile>(INITIAL_PROFILE);
  const [currentField, setCurrentField] = useState<SaintField>("businessName");
  const [agentStage, setAgentStage] = useState<AgentStage>("none");

  // Estado temporal de los 3 micro-pasos del agente
  const [agentName, setAgentName] = useState("");
  const [agentTone, setAgentTone] = useState<AgentTone>("amigable");
  const [simOpen, setSimOpen] = useState(false);

  const [messages, setMessages] = useState<Message[]>(() => {
    const t = formatTime();
    return [
      {
        id: "s-1",
        sender: "bot",
        text: "¡Hola! Bienvenido a Saint. Soy Saint Agent y te ayudaré a configurar tu negocio en unos minutos.",
        time: t,
      },
      {
        id: "s-2",
        sender: "bot",
        text: "¿Cómo se llama tu negocio?",
        time: t,
      },
    ];
  });
  const [input, setInput] = useState("");
  const [typing, setTyping] = useState(false);
  const [saving, setSaving] = useState(false);

  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, typing]);

  function replyAsSaint(text: string, options?: QuickOption[], delayMs = 400) {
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

  function finishAndGo(path: string) {
    if (session?.user?.id) markPanelTourPending(session.user.id);
    endSetup();
    navigate(path, { replace: true });
  }

  function readyOptions(channelsText: string): QuickOption[] {
    const lower = channelsText.toLowerCase();
    return [
      { id: "go-sim", label: "Probar mi agente ahora", value: "__OPEN_SIM__", icon: "bot" },
      ...(lower.includes("whatsapp") || !lower.includes("instagram")
        ? [{ id: "go-wa", label: "Conectar WhatsApp", value: "__GO_WA__", icon: "phone" as const }]
        : []),
      ...(lower.includes("instagram")
        ? [{ id: "go-ig", label: "Conectar Instagram* (asistido)", value: "__GO_IG__", icon: "instagram" as const }]
        : []),
      { id: "go-panel", label: "Entrar a mi panel", value: "__GO_PANEL__", icon: "home" },
    ];
  }

  async function persistAll(finalProfile: SaintProfile) {
    setSaving(true);
    setTyping(true);
    try {
      // Mantiene al usuario dentro del chat aunque active_tenant pase a existir.
      if (session) saveSetupStep(session.user.id, 1);

      // 1) Crear el negocio (si el usuario aún no tiene uno activo)
      if (!session?.active_tenant) {
        await createBusiness({
          business_name: finalProfile.businessName,
          business_type: finalProfile.sector || null,
          description: finalProfile.description || null,
        });
      }

      // 2) Guardar ubicación y zona horaria
      const geo = await geocodeLocation(finalProfile);
      await registrationApi.saveLocation({
        location: {
          address: finalProfile.address || finalProfile.locationText || null,
          city: geo.city,
          state: null,
          country_code: geo.countryCode,
          timezone: geo.timezone,
          lat: geo.lat,
          lng: geo.lng,
          place_id: null,
        },
      });

      // 3) Guardar horarios de atención
      const days = finalProfile.hoursDays ?? parseHoursFromText(finalProfile.hoursText);
      await registrationApi.saveCommercial({
        business_hours: {
          days,
          after_hours_message:
            "Gracias por escribirnos. En este momento estamos fuera de horario; te responderemos apenas abramos.",
        },
      });

      // 4) Guardar perfil inicial en conocimiento si compartió contacto
      if (finalProfile.contact) {
        const knowledgeLines = [
          `Negocio: ${finalProfile.businessName}`,
          finalProfile.sector ? `Sector: ${finalProfile.sector}` : null,
          finalProfile.description ? `Descripción: ${finalProfile.description}` : null,
          finalProfile.locationText ? `Ubicación: ${finalProfile.locationText}` : null,
          finalProfile.hoursText ? `Horario de atención: ${finalProfile.hoursText}` : null,
          `Información de contacto: ${finalProfile.contact}`,
          finalProfile.channels ? `Canales digitales principales: ${finalProfile.channels}` : null,
        ].filter(Boolean);
        await knowledgeApi
          .upload("Perfil del negocio (configurado con Saint)", knowledgeLines.join("\n"))
          .catch(() => {});
      }

      setAgentStage("offer");
      setTyping(false);

      setMessages((prev) => [
        ...prev,
        {
          id: `b-biz-done-${Date.now()}`,
          sender: "bot",
          text: `¡Listo! Guardé toda la información de ${finalProfile.businessName} en tu cuenta.\n\n¿Quieres que dejemos tu agente IA configurado y listo para responder en 2 minutos ahora mismo?`,
          options: [
            { id: "start-ag", label: "Sí, configurar mi agente ahora", value: "__START_AGENT__", icon: "sparkles" },
            { id: "go-panel-now", label: "Entrar al panel primero", value: "__GO_PANEL__", icon: "home" },
          ],
          time: formatTime(),
        },
      ]);
    } catch (err) {
      setTyping(false);
      const msg = errorText(err);
      setMessages((prev) => [
        ...prev,
        {
          id: `b-err-${Date.now()}`,
          sender: "bot",
          text: `Tuve un inconveniente al guardar: ${msg}. ¿Intentamos guardar nuevamente o prefieres corregir algún dato?`,
          options: [
            { id: "retry", label: "Reintentar guardado", value: "__CONFIRM__", icon: "refresh" },
            { id: "fix-n", label: "Corregir nombre", value: "__EDIT_NAME__", icon: "edit" },
          ],
          time: formatTime(),
        },
      ]);
    } finally {
      setSaving(false);
    }
  }

  async function saveAgentIdentity(nameVal: string, toneVal: AgentTone, handoffVal: string) {
    setSaving(true);
    setTyping(true);
    const biz = profile.businessName || session?.active_tenant?.name || "el negocio";
    const builtInstructions = [
      `Eres ${nameVal}, asistente virtual de ${biz}${profile.sector ? ` (${profile.sector})` : ""}.`,
      profile.description ? `Sobre el negocio: ${profile.description}` : null,
      profile.locationText ? `Ubicación: ${profile.locationText}.` : null,
      `Responde con un tono ${TONE_LABELS[toneVal].toLowerCase()}, claro y servicial.`,
    ]
      .filter(Boolean)
      .join(" ");

    try {
      await agentApi.update({
        name: nameVal,
        tone: toneVal,
        use_emojis: true,
        instructions: builtInstructions,
        handoff_instructions: handoffVal,
      });
      setAgentStage("agent_knowledge");
      setTyping(false);
      setMessages((prev) => [
        ...prev,
        {
          id: `b-ag-saved-${Date.now()}`,
          sender: "bot",
          text: `¡Genial! Guardé la personalidad de "${nameVal}" (tono ${TONE_LABELS[toneVal]}).\n\nAhora, si quieres, sube un archivo (PDF, imagen o texto con tus precios, menú o preguntas frecuentes) o escríbeme información clave para que tu agente la aprenda:`,
          options: [
            { id: "up-file", label: "Subir archivo (PDF, imagen o texto)", value: "__UPLOAD_FILE__", icon: "upload" },
            { id: "skip-kn", label: "Omitir por ahora", value: "__SKIP_KNOWLEDGE__", icon: "chevronRight" },
          ],
          time: formatTime(),
        },
      ]);
    } catch (err) {
      setTyping(false);
      replyAsSaint(
        `No pude guardar la personalidad del agente: ${errorText(err)}. Puedes continuar o intentarlo desde tu panel.`,
        readyOptions(profile.channels),
      );
      setAgentStage("agent_ready");
    } finally {
      setSaving(false);
    }
  }

  async function handleFileUpload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;

    setMessages((prev) => [
      ...prev.map((m) => (m.options ? { ...m, options: undefined } : m)),
      { id: `u-file-${Date.now()}`, sender: "user", text: `Archivo adjunto: ${file.name}`, time: formatTime() },
    ]);

    setSaving(true);
    setTyping(true);
    try {
      await knowledgeApi.uploadFile(file);
      setAgentStage("agent_ready");
      setTyping(false);
      setMessages((prev) => [
        ...prev,
        {
          id: `b-kn-ok-${Date.now()}`,
          sender: "bot",
          text: `¡Recibí "${file.name}"! Ya se está procesando para que ${agentName || "tu agente"} lo use al responder.\n\n¡Tu agente está listo! Pruébalo ahora mismo en el simulador, conecta un canal o entra a tu panel:`,
          options: readyOptions(profile.channels),
          time: formatTime(),
        },
      ]);
    } catch (err) {
      setTyping(false);
      replyAsSaint(
        `No pude procesar "${file.name}": ${errorText(err)}. Puedes intentar con otro archivo, escribirme la información o continuar.`,
        [
          { id: "up-retry", label: "Subir otro archivo", value: "__UPLOAD_FILE__", icon: "upload" },
          { id: "skip-kn2", label: "Continuar sin archivo", value: "__SKIP_KNOWLEDGE__", icon: "chevronRight" },
        ],
      );
    } finally {
      setSaving(false);
    }
  }

  async function handleTextKnowledge(text: string) {
    setSaving(true);
    setTyping(true);
    try {
      await knowledgeApi.upload("Información inicial del negocio", text);
      setAgentStage("agent_ready");
      setTyping(false);
      setMessages((prev) => [
        ...prev,
        {
          id: `b-kn-txt-${Date.now()}`,
          sender: "bot",
          text: `¡Anotado! Guardé esa información para que ${agentName || "tu agente"} la consulte al responder.\n\n¡Tu agente ya está listo! Pruébalo en el simulador, conecta tus canales o entra a tu panel:`,
          options: readyOptions(profile.channels),
          time: formatTime(),
        },
      ]);
    } catch (err) {
      setTyping(false);
      replyAsSaint(
        `No pude guardar esa información: ${errorText(err)}. Podemos continuar y agregarla luego en Contenido.`,
        readyOptions(profile.channels),
      );
      setAgentStage("agent_ready");
    } finally {
      setSaving(false);
    }
  }

  function processAnswer(rawValue: string, displayLabel?: string) {
    if (typing || saving) return;

    // Acciones globales de navegación / simulador / selector de archivo
    if (rawValue === "__GO_PANEL__") {
      finishAndGo("/");
      return;
    }
    if (rawValue === "__GO_WA__") {
      finishAndGo("/cuenta/telefono");
      return;
    }
    if (rawValue === "__GO_IG__") {
      finishAndGo("/cuenta/instagram");
      return;
    }
    if (rawValue === "__OPEN_SIM__") {
      setSimOpen(true);
      return;
    }
    if (rawValue === "__UPLOAD_FILE__") {
      fileRef.current?.click();
      return;
    }

    const shown = (displayLabel || rawValue).trim();
    if (!shown) return;

    // Quitar opciones del último mensaje para mantener limpio el hilo
    setMessages((prev) => [
      ...prev.map((m) => (m.options ? { ...m, options: undefined } : m)),
      { id: `u-${Date.now()}`, sender: "user", text: shown, time: formatTime() },
    ]);

    // --- FASE B: 3 micro-pasos asistidos del agente ---
    if (agentStage === "offer") {
      if (rawValue === "__START_AGENT__" || /^(s[ií]|si|claro|ok|dale|vamos|empecemos)/i.test(rawValue.trim())) {
        const suggested = `Asistente de ${profile.businessName || "tu negocio"}`;
        setAgentStage("agent_name");
        replyAsSaint(
          `¡Excelente! ¿Cómo quieres que se llame tu agente cuando salude a tus clientes?`,
          [{ id: "sug-ag-name", label: suggested, value: suggested, icon: "bot" }],
        );
      } else {
        finishAndGo("/");
      }
      return;
    }

    if (agentStage === "agent_name") {
      const cleaned = rawValue.replace(/^(que se llame|llámalo|llamalo|nombre:?)\s+/i, "").trim().slice(0, 80);
      if (cleaned.length < 2) {
        replyAsSaint("Escribe un nombre de al menos 2 letras para tu agente.");
        return;
      }
      setAgentName(cleaned);
      setAgentStage("agent_tone");
      replyAsSaint(`¡Me gusta "${cleaned}"! ¿Con qué tono prefieres que responda a tus clientes?`, TONE_OPTIONS);
      return;
    }

    if (agentStage === "agent_tone") {
      const detected = detectTone(rawValue) ?? "amigable";
      setAgentTone(detected);
      setAgentStage("agent_handoff");
      replyAsSaint(
        `Perfecto, tono ${TONE_LABELS[detected].toLowerCase()}. ¿En qué casos debe ${agentName} pasar la conversación a una persona de tu equipo?`,
        [
          {
            id: "ho-human",
            label: "Si piden hablar con un humano o factura",
            value: "Pasar a un humano si el cliente pide hablar con una persona, solicita factura o tiene un reclamo.",
          },
          {
            id: "ho-pay",
            label: "Cuando haya pagos o reclamos",
            value: "Escalar a un humano cuando haya confirmaciones de pago, devoluciones o reclamos.",
          },
          { id: "ho-skip", label: "Omitir por ahora", value: "__SKIP_HANDOFF__" },
        ],
      );
      return;
    }

    if (agentStage === "agent_handoff") {
      const handoffText = rawValue === "__SKIP_HANDOFF__" || isSkipIntent(rawValue) ? "" : rawValue.trim();
      void saveAgentIdentity(agentName || `Asistente de ${profile.businessName}`, agentTone, handoffText);
      return;
    }

    if (agentStage === "agent_knowledge") {
      if (rawValue === "__SKIP_KNOWLEDGE__" || isSkipIntent(rawValue)) {
        setAgentStage("agent_ready");
        replyAsSaint(
          `¡Sin problema, podrás subir PDFs o imágenes cuando quieras desde Contenido!\n\nTu agente "${agentName || "Saint"}" ya está listo. Pruébalo ahora en el simulador, conecta un canal o entra a tu panel:`,
          readyOptions(profile.channels),
        );
        return;
      }
      void handleTextKnowledge(rawValue.trim());
      return;
    }

    if (agentStage === "agent_ready") {
      const lower = rawValue.toLowerCase();
      if (lower.includes("probar") || lower.includes("simul")) {
        setSimOpen(true);
        return;
      }
      if (lower.includes("whatsapp")) {
        finishAndGo("/cuenta/telefono");
        return;
      }
      if (lower.includes("instagram")) {
        finishAndGo("/cuenta/instagram");
        return;
      }
      replyAsSaint("Elige una acción para continuar:", readyOptions(profile.channels));
      return;
    }

    // --- FASE A: Configuración del negocio ---
    if (
      rawValue === "__CONFIRM__" ||
      (currentField === "confirm" && /^(s[ií]|si|ok|claro|perfecto|listo|guardar|confirmar|adelante)/i.test(rawValue.trim()))
    ) {
      void persistAll(profile);
      return;
    }

    // Corrección explícita en cualquier momento
    const correction = detectCorrectionField(rawValue);
    if (correction) {
      setCurrentField(correction);
      const q = questionFor(correction, profile);
      replyAsSaint(`Claro, corrijamos eso. ${q.text}`, q.options);
      return;
    }

    // Actualizar perfil según el campo actual (y extraer info extra si el cliente se adelantó)
    const next: SaintProfile = { ...profile };

    if (currentField === "businessName") {
      const cleaned = cleanBusinessName(rawValue);
      if (cleaned.length < 2) {
        replyAsSaint("Necesito un nombre comercial un poco más completo para tu negocio. ¿Cómo se llama?");
        return;
      }
      next.businessName = cleaned;
      const inferredSector = detectSector(rawValue);
      if (inferredSector && !next.sector) next.sector = inferredSector;
      const inferredCity = detectCity(rawValue);
      if (inferredCity && !next.locationText) {
        next.city = inferredCity.city;
        next.countryCode = inferredCity.countryCode;
        next.timezone = inferredCity.timezone;
      }
    } else if (currentField === "sector") {
      next.sector = detectSector(rawValue) || rawValue.trim().slice(0, 80);
    } else if (currentField === "description") {
      if (isSkipIntent(rawValue)) {
        next.descriptionSkipped = true;
        next.description = "";
      } else {
        next.description = rawValue.trim().slice(0, 500);
      }
    } else if (currentField === "location") {
      if (rawValue.trim().length < 2) {
        replyAsSaint("Dime al menos la ciudad o zona donde atiendes para ajustar tu zona horaria.");
        return;
      }
      const detected = detectCity(rawValue);
      next.locationText = rawValue.trim();
      next.address = rawValue.trim();
      if (detected) {
        next.city = detected.city;
        next.countryCode = detected.countryCode;
        next.timezone = detected.timezone;
      } else {
        next.city = rawValue.trim().slice(0, 60);
      }
    } else if (currentField === "hours") {
      next.hoursText = rawValue.trim();
      next.hoursDays = parseHoursFromText(rawValue);
    } else if (currentField === "contact") {
      if (isSkipIntent(rawValue)) {
        next.contactSkipped = true;
        next.contact = "";
      } else {
        next.contact = rawValue.trim();
      }
    } else if (currentField === "channels") {
      next.channels = rawValue.trim();
    } else if (currentField === "confirm") {
      replyAsSaint(
        "Si deseas cambiar algún dato dime cuál (por ejemplo: «corregir nombre», «corregir ubicación» o «corregir horario»), o confirma para guardar.",
        questionFor("confirm", next).options,
      );
      return;
    }

    setProfile(next);
    const nextField = nextMissingField(next);
    setCurrentField(nextField);
    const q = questionFor(nextField, next);
    replyAsSaint(q.text, q.options);
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    const text = input.trim();
    if (!text) return;
    setInput("");
    processAnswer(text);
  }

  const hasStarted = messages.some((m) => m.sender === "user");

  return (
    <div className={hasStarted ? "Saint-page Saint-started" : "Saint-page Saint-idle"}>
      <input
        ref={fileRef}
        type="file"
        accept=".pdf,.txt,.md,.png,.jpg,.jpeg,.webp"
        style={{ display: "none" }}
        onChange={(e) => void handleFileUpload(e)}
      />

      <header className="Saint-top" style={{ justifyContent: "flex-end" }}>
        <div className="Saint-top-actions">
          <button type="button" className="btn btn-ghost btn-small" onClick={() => void logout()}>
            Cerrar sesión
          </button>
        </div>
      </header>

      <main className="Saint-card" aria-label="Conversación de configuración con Saint">
        <div className="Saint-head">
          <div className="Saint-head-profile">
            <SaintAvatar size="lg" />
            <div>
              <h1 className="Saint-head-title">Saint Agent</h1>
              <span className="Saint-head-status">
                <span className="Saint-head-dot" />
                {typing || saving ? "Escribiendo…" : "En línea"}
              </span>
            </div>
          </div>
          <div className="Saint-head-mobile-actions">
            <button
              type="button"
              className="Saint-head-icon-btn"
              aria-label="Cerrar sesión"
              title="Cerrar sesión"
              onClick={() => void logout()}
            >
              <Icon name="logout" size={18} />
            </button>
          </div>
        </div>

        {/* Pantalla de bienvenida minimalista estilo ChatGPT/Gemini (solo escritorio antes del primer mensaje) */}
        {!hasStarted && (
          <section className="Saint-welcome" aria-label="Bienvenida de Saint">
            <SaintAvatar size="lg" />
            <h1 className="Saint-welcome-title">¡Hola! Soy Saint Agent. ¿Empezamos?</h1>
            <p className="Saint-welcome-sub">
              Estoy aquí para ayudarte a configurar tu negocio en Saint. Vamos a hacerlo de manera sencilla y rápida.
            </p>
            <p className="Saint-welcome-prompt">¿Cómo se llama tu negocio?</p>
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
                        <div className="Saint-options" role="group" aria-label="Respuestas rápidas">
                          {m.options.map((opt) => (
                            <button
                              key={opt.id}
                              type="button"
                              className="Saint-option-btn"
                              disabled={typing || saving}
                              onClick={() => processAnswer(opt.value, opt.label)}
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
              <div className="Saint-row Saint-row-bot" aria-label="Saint está escribiendo">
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
                placeholder={
                  agentStage === "agent_knowledge"
                    ? "Escribe información clave o sube un archivo arriba..."
                    : "Escribe tu respuesta..."
                }
                value={input}
                disabled={typing || saving}
                onChange={(e) => setInput(e.target.value)}
                aria-label="Escribe tu respuesta"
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

      <AgentSimulator
        open={simOpen}
        agentName={agentName || `Asistente de ${profile.businessName || "Saint"}`}
        onClose={() => setSimOpen(false)}
      />
    </div>
  );
        }
