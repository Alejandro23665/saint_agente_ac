/**
 * Pantalla principal del Modo simple: /.
 *
 * Estética limpia e intuitiva inspirada en apps bancarias modernas con la identidad
 * visual de Saint: bienvenida personalizada, estado real del asistente, 6 acciones
 * rápidas circulares y barra "¿Necesitas algo más? · Pregúntale a Saint...".
 */
import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";

import { useAuth } from "../auth/session";
import { completePanelTour, hasPendingPanelTour } from "../auth/setupProgress";
import { Button } from "../components/Button";
import { Icon } from "../components/Icon";
import { Modal } from "../components/Modal";
import { useDashboard, useInboxCounts } from "../layout/dashboard";
import { PanelTour } from "./PanelTour";

interface AskReply {
  text: string;
  actions?: { label: string; to: string }[];
}

const SUGGESTED_PROMPTS = [
  "¿Tengo conversaciones pendientes?",
  "¿Cómo puedo cambiar mi horario?",
  "Quiero actualizar mi catálogo",
  "Ayúdame a revisar mi agente",
];

export function SimpleHome() {
  const navigate = useNavigate();
  const { session } = useAuth();
  const { numbers, instagram, hours, agent, knowledge, tenant } = useDashboard();
  const counts = useInboxCounts();

  const [query, setQuery] = useState("");
  const [reply, setReply] = useState<AskReply | null>(null);
  const [ordersOpen, setOrdersOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const [tourOpen, setTourOpen] = useState(false);

  useEffect(() => {
    if (session?.user?.id && hasPendingPanelTour(session.user.id)) {
      setTourOpen(true);
    }
  }, [session?.user?.id]);

  const firstName = session?.user.full_name?.split(" ")[0] || "bienvenido";
  const openCount = counts?.open ?? 0;
  const waitingCount = counts?.waiting ?? 0;

  const waConnected = Array.isArray(numbers) && numbers.some((n) => n.status === "open");
  const igConnected = Array.isArray(instagram) && instagram.some((a) => a.status === "open");
  const hasChannel = waConnected || igConnected;
  const botAllowed = tenant?.subscription?.bot_allowed !== false;

  // Pasos reales pendientes para activar el agente (desaparece al completar los 3)
  const checklistReady = agent !== null && knowledge !== null && (numbers !== null || instagram !== null);
  const setupTasks = [
    {
      id: "personality",
      label: "Configurar personalidad de tu agente",
      sub: "Define nombre, tono y reglas conversando con Saint Agent",
      to: "/agente/personalidad",
      done: (agent?.version ?? 1) > 1,
    },
    {
      id: "knowledge",
      label: "Subir conocimiento de tu negocio",
      sub: "PDF, foto del menú, lista de precios o texto clave",
      to: "/agente/contenido",
      done: Array.isArray(knowledge) && knowledge.some((k) => k.status === "ready" || k.status === "processing"),
    },
    {
      id: "channel",
      label: "Conectar WhatsApp o Instagram",
      sub: "Vincula tu canal para que el agente atienda clientes en vivo",
      to: "/cuenta/telefono",
      done: hasChannel,
    },
  ];
  const pendingCount = setupTasks.filter((t) => !t.done).length;

  // Estado real del asistente (nunca inventado)
  const assistantStatus = !botAllowed
    ? {
        label: "En pausa",
        dotClass: "simple-dot simple-dot-warn",
        desc: "El agente está pausado por estado de suscripción. Tus mensajes siguen llegando a la bandeja.",
        to: "/consumo",
      }
    : hasChannel
      ? {
          label: "En línea",
          dotClass: "simple-dot simple-dot-online",
          desc: `Tu agente está trabajando y atendiendo a tus clientes (${[
            waConnected ? "WhatsApp" : null,
            igConnected ? "Instagram" : null,
          ]
            .filter(Boolean)
            .join(" y ")}).`,
          to: "/agente/personalidad",
        }
      : {
          label: "Sin canales conectados",
          dotClass: "simple-dot simple-dot-off",
          desc: "Conecta WhatsApp o Instagram para que tu agente empiece a atender a tus clientes.",
          to: "/cuenta/telefono",
        };

  function answerQuestion(raw: string) {
    const text = raw.trim();
    if (!text) return;
    const lower = text.toLowerCase();
    setQuery("");

    if (lower.includes("pedido")) {
      setReply({
        text: "El módulo dedicado de Pedidos aún no está habilitado para tu cuenta. Mientras tanto, puedes revisar las solicitudes y pedidos de tus clientes directamente en Conversaciones.",
        actions: [{ label: "Abrir Conversaciones", to: "/bandeja" }],
      });
      return;
    }

    if (lower.includes("conversaci") || lower.includes("pendiente") || lower.includes("chat") || lower.includes("mensaje")) {
      setReply({
        text:
          waitingCount > 0
            ? `Tienes ${openCount} conversaciones abiertas y ${waitingCount} esperando respuesta de tu equipo.`
            : `Tienes ${openCount} conversaciones abiertas y ninguna pendiente de atención humana ahora mismo.`,
        actions: [{ label: "Ver Conversaciones", to: "/bandeja" }],
      });
      return;
    }

    if (lower.includes("horario") || lower.includes("hora") || lower.includes("abierto") || lower.includes("cerrado")) {
      const stateText = hours
        ? hours.open_now
          ? "Según tu configuración actual, tu negocio figura como Abierto ahora."
          : "Según tu configuración actual, tu negocio está Fuera de horario."
        : "Puedes consultar y editar tus días y franjas de atención en Horarios.";
      setReply({
        text: `${stateText} Desde la sección de Horarios puedes actualizar tus días y el mensaje fuera de horario.`,
        actions: [{ label: "Ir a Horarios", to: "/cuenta/horario" }],
      });
      return;
    }

    if (lower.includes("catálogo") || lower.includes("catalogo") || lower.includes("producto") || lower.includes("pdf") || lower.includes("precio")) {
      setReply({
        text: "Puedes administrar tu catálogo o subir archivos PDF, textos e imágenes en Contenido para que tu agente responda con precios y detalles actualizados.",
        actions: [
          { label: "Ir a Catálogo", to: "/agente/catalogo" },
          { label: "Subir Contenido / PDF", to: "/agente/contenido" },
        ],
      });
      return;
    }

    if (lower.includes("whatsapp") || lower.includes("instagram") || lower.includes("canal") || lower.includes("conectar")) {
      setReply({
        text: `Estado actual de canales: WhatsApp (${waConnected ? "Conectado" : "Sin conectar"}) · Instagram (${igConnected ? "Conectado" : "Sin conectar"}).`,
        actions: [
          { label: "Configurar WhatsApp", to: "/cuenta/telefono" },
          { label: "Configurar Instagram", to: "/cuenta/instagram" },
        ],
      });
      return;
    }

    if (lower.includes("agente") || lower.includes("tono") || lower.includes("instruccion") || lower.includes("personalidad") || lower.includes("probar")) {
      setReply({
        text: agent
          ? `Tu agente actual se llama "${agent.name}" (versión v${agent.version}). Puedes ajustar su nombre, tono, instrucciones o probarlo en el simulador conversando con Saint Agent.`
          : "Puedes revisar y configurar tu agente desde la sección Mi agente.",
        actions: [{ label: "Abrir Mi agente", to: "/agente/personalidad" }],
      });
      return;
    }

    setReply({
      text: "Puedo llevarte directamente a tus Conversaciones, Horarios, Catálogo, Mi agente o la conexión de WhatsApp e Instagram. ¿A cuál deseas ir?",
      actions: [
        { label: "Conversaciones", to: "/bandeja" },
        { label: "Mi agente", to: "/agente/personalidad" },
        { label: "Horarios", to: "/cuenta/horario" },
      ],
    });
  }

  function handleAskSubmit(event: FormEvent) {
    event.preventDefault();
    answerQuestion(query);
  }

  return (
    <main className="simple-main">
      {/* Bienvenida */}
      <section className="simple-welcome">
        <h1>¡Hola, {firstName}!</h1>
        <p>¿Qué deseas hacer hoy con tu negocio?</p>
      </section>

      {/* Estado real del asistente */}
      <Link to={assistantStatus.to} className="simple-status-card" aria-label="Estado de tu asistente" data-tour="status">
        <div className="simple-status-left">
          <span className="simple-status-avatar" aria-hidden="true">
            <img src="/favicon.png" alt="" />
          </span>
          <div style={{ minWidth: 0 }}>
            <div className="simple-status-kicker">
              <strong>{agent?.name || "Tu asistente"}</strong>
              <span className="simple-status-pill">
                <span className={assistantStatus.dotClass} />
                {assistantStatus.label}
              </span>
            </div>
            <p className="simple-status-desc">{assistantStatus.desc}</p>
          </div>
        </div>
        <span className="simple-status-arrow" aria-hidden="true">
          <Icon name="chevronRight" size={20} />
        </span>
      </Link>

      {/* Pendientes reales de activación (solo visible si falta algún paso) */}
      {checklistReady && pendingCount > 0 && (
        <section className="simple-checklist-card" aria-label="Pasos pendientes para activar tu agente">
          <div className="simple-checklist-head">
            <div>
              <h2>Termina de activar tu agente</h2>
              <p>Completa estos pasos para que atienda a tus clientes de forma automática.</p>
            </div>
            <span className="pill pill-ice">
              {pendingCount === 1 ? "Falta 1 paso" : `Faltan ${pendingCount} pasos`}
            </span>
          </div>
          <div className="simple-checklist-list">
            {setupTasks.map((task) => (
              <Link
                key={task.id}
                to={task.to}
                className={task.done ? "simple-check-row simple-check-done" : "simple-check-row"}
              >
                <span className={task.done ? "simple-check-dot simple-check-dot-done" : "simple-check-dot"}>
                  {task.done ? <Icon name="check" size={14} /> : <Icon name="chevronRight" size={14} />}
                </span>
                <span className="simple-check-copy">
                  <strong>{task.label}</strong>
                  <small>{task.done ? "Completado" : task.sub}</small>
                </span>
                {!task.done && <Icon name="chevronRight" size={16} className="simple-check-arrow" />}
              </Link>
            ))}
          </div>
        </section>
      )}

      {/* Acciones rápidas circulares */}
      <section aria-label="Acciones rápidas">
        <h2 className="simple-section-title">Acciones rápidas</h2>
        <div className="simple-actions-grid" data-tour="actions">
          <Link to="/bandeja" className="simple-action">
            <span className="simple-circle simple-circle-blue">
              <Icon name="chat" size={26} />
              {waitingCount > 0 && <span className="simple-action-badge">{waitingCount}</span>}
            </span>
            <span className="simple-action-label">Conversaciones</span>
            {openCount > 0 && <span className="simple-action-sub">{openCount} abiertas</span>}
          </Link>

          <Link to="/clientes" className="simple-action">
            <span className="simple-circle simple-circle-blue"><Icon name="team" size={26} /></span>
            <span className="simple-action-label">Clientes</span>
          </Link>

          <Link to="/reglas" className="simple-action">
            <span className="simple-circle simple-circle-violet"><Icon name="settings" size={26} /></span>
            <span className="simple-action-label">Reglas</span>
          </Link>

          <Link to="/calidad" className="simple-action">
            <span className="simple-circle simple-circle-blue"><Icon name="shield" size={26} /></span>
            <span className="simple-action-label">Calidad</span>
          </Link>

          <Link to="/embudos" className="simple-action">
            <span className="simple-circle simple-circle-violet"><Icon name="package" size={26} /></span>
            <span className="simple-action-label">Embudos</span>
          </Link>

          <button type="button" className="simple-action" onClick={() => setOrdersOpen(true)}>
            <span className="simple-circle simple-circle-violet">
              <Icon name="package" size={26} />
            </span>
            <span className="simple-action-label">Pedidos</span>
            <span className="simple-action-sub">Próximamente</span>
          </button>

          <Link to="/agente/catalogo" className="simple-action">
            <span className="simple-circle simple-circle-cyan">
              <Icon name="book" size={26} />
            </span>
            <span className="simple-action-label">Catálogo</span>
          </Link>

          <Link to="/cuenta/horario" className="simple-action">
            <span className="simple-circle simple-circle-green">
              <Icon name="clock" size={26} />
            </span>
            <span className="simple-action-label">Horarios</span>
            {hours && (
              <span className="simple-action-sub">{hours.open_now ? "Abierto" : "Cerrado"}</span>
            )}
          </Link>

          <Link to="/agente/personalidad" className="simple-action">
            <span className="simple-circle simple-circle-navy">
              <Icon name="bot" size={26} />
            </span>
            <span className="simple-action-label">Mi agente</span>
            {agent && <span className="simple-action-sub">v{agent.version}</span>}
          </Link>

          <button type="button" className="simple-action" onClick={() => setHelpOpen(true)}>
            <span className="simple-circle simple-circle-amber">
              <Icon name="help" size={26} />
            </span>
            <span className="simple-action-label">Ayuda</span>
          </button>
        </div>
      </section>

      {/* Interacción con Saint */}
      <section className="simple-ask-box" aria-label="Pregúntale a Saint" data-tour="ask">
        <div className="simple-ask-head">
          <h2>¿Necesitas algo más?</h2>
        </div>

        <form className="simple-ask-form" onSubmit={handleAskSubmit}>
          <span className="simple-ask-logo" aria-hidden="true">
            <img src="/favicon.png" alt="" />
          </span>
          <input
            type="text"
            className="simple-ask-input"
            placeholder="Pregúntale a Saint..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            aria-label="Pregúntale a Saint"
          />
          <button type="submit" className="simple-ask-send" disabled={!query.trim()} aria-label="Enviar consulta">
            <Icon name="send" size={17} />
          </button>
        </form>

        <div className="simple-ask-chips">
          {SUGGESTED_PROMPTS.map((prompt) => (
            <button
              key={prompt}
              type="button"
              className="simple-ask-chip"
              onClick={() => answerQuestion(prompt)}
            >
              {prompt}
            </button>
          ))}
        </div>

        {reply && (
          <div className="simple-ask-reply" role="status">
            <p>{reply.text}</p>
            {reply.actions && reply.actions.length > 0 && (
              <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
                {reply.actions.map((act) => (
                  <Button key={act.to} small onClick={() => navigate(act.to)}>
                    {act.label}
                  </Button>
                ))}
              </div>
            )}
          </div>
        )}
      </section>

      {/* Modal honesto de Pedidos */}
      {ordersOpen && (
        <Modal title="Pedidos" onClose={() => setOrdersOpen(false)}>
          <div className="stack" style={{ gap: 14 }}>
            <p style={{ margin: 0, lineHeight: 1.55 }}>
              El módulo dedicado de gestión de pedidos todavía no está activo para este negocio.
              Mientras tanto, puedes consultar los pedidos que llegan por WhatsApp o Instagram directamente
              desde tu bandeja de <strong>Conversaciones</strong>.
            </p>
            <div className="row" style={{ justifyContent: "flex-end", gap: 8 }}>
              <Button variant="secondary" small onClick={() => setOrdersOpen(false)}>
                Cerrar
              </Button>
              <Button
                small
                onClick={() => {
                  setOrdersOpen(false);
                  navigate("/bandeja");
                }}
              >
                Ir a Conversaciones
              </Button>
            </div>
          </div>
        </Modal>
      )}

      {/* Modal de Ayuda y accesos útiles */}
      {helpOpen && (
        <Modal title="Ayuda y accesos rápidos" onClose={() => setHelpOpen(false)}>
          <div className="stack" style={{ gap: 10 }}>
            <p className="muted" style={{ margin: "0 0 4px", fontSize: "0.9rem" }}>
              Accesos directos para configurar y operar tu cuenta de Saint:
            </p>
            <Link to="/cuenta/telefono" className="simple-popover-item" onClick={() => setHelpOpen(false)}>
              <span>Conectar o revisar WhatsApp</span>
              <Icon name="chevronRight" size={16} />
            </Link>
            <Link to="/cuenta/instagram" className="simple-popover-item" onClick={() => setHelpOpen(false)}>
              <span>Conectar o revisar Instagram</span>
              <Icon name="chevronRight" size={16} />
            </Link>
            <Link to="/agente/contenido" className="simple-popover-item" onClick={() => setHelpOpen(false)}>
              <span>Subir documentos o PDFs para tu agente</span>
              <Icon name="chevronRight" size={16} />
            </Link>
            <Link to="/equipo" className="simple-popover-item" onClick={() => setHelpOpen(false)}>
              <span>Gestionar equipo e invitaciones</span>
              <Icon name="chevronRight" size={16} />
            </Link>
            <Link to="/consumo" className="simple-popover-item" onClick={() => setHelpOpen(false)}>
              <span>Ver consumo y estado del plan</span>
              <Icon name="chevronRight" size={16} />
            </Link>
          </div>
        </Modal>
      )}
      <PanelTour
        open={tourOpen}
        onClose={() => {
          completePanelTour();
          setTourOpen(false);
        }}
      />
    </main>
  );
}
