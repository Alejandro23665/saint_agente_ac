import { useEffect, useState } from "react";
import { Headset, LayoutGrid } from "lucide-react";
import { useSpace, readKey, remember } from "./Workspace";
import { destinations } from "./destinations";
import { useInboxList } from "../lib/useInboxList";
import { contactName, previewText } from "../lib/inbox";
import { timeAgo } from "../lib/format";
import { useRole } from "../auth/session";
import { Link, useNavigate } from "react-router-dom";

import { useAuth } from "../auth/session";
import { completePanelTour, hasPendingPanelTour } from "../auth/setupProgress";
import { Button } from "../components/Button";
import { Icon } from "../components/Icon";
import { Modal } from "../components/Modal";
import { useDashboard, useInboxCounts } from "../layout/dashboard";
import { PanelTour } from "./PanelTour";

const shortcutIcons: Record<string, string> = {
  clientes: "team",
  embudos: "package",
  soporte: "help",
  agenda: "calendar",
  seguimientos: "calendar",
  campanas: "phoneCall",
  cotizaciones: "book",
  pedidos: "package",
  analiticas: "chart",
  catalogo: "layers",
  horario: "calendar",
  reglas: "sliders",
  historial: "history",
  personalidad: "user",
  contenido: "book",
  intenciones: "bot",
  fuentes: "database",
  crear: "plus",
  calidad: "shield",
  cuenta: "user",
  negocio: "store",
  whatsapp: "phoneCall",
  instagram: "instagram",
  comentarios_ig: "instagram",
  equipo: "team",
  ajustes: "settings",
  consumo: "chart",
};

export function SimpleHome() {
  const navigate = useNavigate();
  const { session } = useAuth();
  const { numbers, instagram, agent, knowledge, tenant } = useDashboard();
  const counts = useInboxCounts();

  const { scope, find } = useSpace();
  const { canEdit } = useRole();
  const recent = useInboxList({ status: "open" });
  const last = readKey(scope + "last");
  const chats = (Array.isArray(recent.rows) ? recent.rows.filter((c) => c?.contact) : [])
    .sort((a, b) => Number(b.id === last) - Number(a.id === last))
    .slice(0, 3);
  const [pinned, setPinned] = useState(() => (readKey(scope + "pins") || "").split(",").filter(Boolean));
  const [customize, setCustomize] = useState(false);
  const visits = (path: string) => Number(readKey(scope + "visits:" + path) || 0);
  const links = destinations
    .filter(([key]) => !["admin", "inicio", "conversaciones"].includes(key) && (key !== "consumo" || canEdit))
    .sort((a, b) => Number(pinned.includes(b[0])) - Number(pinned.includes(a[0])) || visits(b[2]) - visits(a[2]));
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
      icon: "user",
      label: "Configurar personalidad de tu agente",
      sub: "Define nombre, tono y reglas conversando con Saint Agent",
      to: "/agente/personalidad",
      done: (agent?.version ?? 1) > 1,
    },
    {
      id: "knowledge",
      icon: "layers",
      label: "Subir conocimiento de tu negocio",
      sub: "PDF, foto del menú, lista de precios o texto clave",
      to: "/agente/contenido",
      done: Array.isArray(knowledge) && knowledge.some((k) => k.status === "ready" || k.status === "processing"),
    },
    {
      id: "channel",
      icon: "link",
      label: "Conectar WhatsApp o Instagram",
      sub: "Vincula tu canal para que el agente atienda clientes en vivo",
      to: "/cuenta/telefono",
      done: hasChannel,
    },
  ];
  const pendingCount = setupTasks.filter((t) => !t.done).length;

  const channelStatus = [waConnected && "WhatsApp conectado", igConnected && "Instagram conectado"]
    .filter(Boolean)
    .join(" · ");

  return (
    <main className="work-home">
      <header className="home-hero">
        <div className="home-hero-art" aria-hidden="true" />
        <h1>¡Hola, {firstName}!</h1>
        <button data-tour="ask" className="home-find" onClick={() => find()}>
          <span>¿Qué necesitas hacer en {session?.active_tenant?.name}?</span>
          <Icon name="chevronRight" />
        </button>
      </header>
      <div className="home-suggestions">
        <Link to="/bandeja?waiting=1">Ver pendientes</Link>
        <Link to="/agente/personalidad">Revisar mi agente</Link>
        <Link to="/agente/catalogo">Actualizar catálogo</Link>
      </div>
      {chats.length > 0 && (
        <section>
          <h2>Continuar donde lo dejaste</h2>
          {chats.map((c) => (
            <Link key={c.id} className="resume-chat" to={"/bandeja/" + c.id}>
              <strong>{contactName(c)}</strong>
              <span>{previewText(c)}</span>
              <small>{c.last_message_at && timeAgo(c.last_message_at)}</small>
            </Link>
          ))}
        </section>
      )}
      <section data-tour="actions">
        <div className="work-heading">
          <h2>Accesos frecuentes</h2>
          <button className="link-button" onClick={() => setCustomize(true)}>
            Personalizar
          </button>
        </div>
        {customize && (
          <Modal title="Fijar accesos" onClose={() => setCustomize(false)}>
            <p>Elige hasta cuatro. Los demás se ordenan según tu actividad en este navegador.</p>
            {links
              .slice()
              .sort((a, b) => a[1].localeCompare(b[1], "es"))
              .map(([key, label]) => (
                <label className="check" key={key}>
                  <input
                    type="checkbox"
                    checked={pinned.includes(key)}
                    disabled={pinned.length >= 4 && !pinned.includes(key)}
                    onChange={(e) => {
                      const next = e.target.checked ? [...pinned, key] : pinned.filter((x) => x !== key);
                      remember(scope + "pins", next.join(","));
                      setPinned(next);
                    }}
                  />{" "}
                  {label}
                </label>
              ))}
          </Modal>
        )}
        <div className="home-shortcuts">
          <Link to="/bandeja" className="home-inbox">
            <Icon name="chat" size={38} />
            <span>
              Conversaciones
              {counts && (
                <small>
                  {openCount} {openCount === 1 ? "abierta" : "abiertas"} · {waitingCount}{" "}
                  {waitingCount === 1 ? "pendiente" : "pendientes"}
                </small>
              )}
            </span>
          </Link>
          {links.slice(0, 4).map(([key, label, to]) => (
            <Link key={key} to={to}>
              {key === "agente" ? (
                <Headset aria-hidden="true" size={26} strokeWidth={1.75} />
              ) : (
                <Icon name={shortcutIcons[key] ?? "panel"} size={26} />
              )}
              {label}
            </Link>
          ))}
          <button onClick={() => find()}>
            <LayoutGrid aria-hidden="true" size={26} strokeWidth={1.75} />
            Ver todo
          </button>
        </div>
      </section>
      <div className="work-status" data-tour="status">
        <Link to="/cuenta" data-disconnected={!hasChannel && !!numbers && !!instagram}>
          {channelStatus || (numbers && instagram ? "Sin canales conectados" : "Revisar canales")}
        </Link>
        {!botAllowed && (
          <Link aria-label="Estado de tu asistente" to={canEdit ? "/consumo" : "/cuenta"}>
            <strong>El agente está pausado por estado de suscripción.</strong>
          </Link>
        )}
        <button onClick={() => setOrdersOpen(true)}>Pedidos</button>
        <button onClick={() => setHelpOpen(true)}>Ayuda</button>
      </div>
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
                  {task.done ? <Icon name="check" size={14} /> : <Icon name={task.icon} size={20} />}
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

      {/* Modal honesto de Pedidos */}
      {ordersOpen && (
        <Modal title="Pedidos" onClose={() => setOrdersOpen(false)}>
          <div className="stack" style={{ gap: 14 }}>
            <p style={{ margin: 0, lineHeight: 1.55 }}>
              El módulo dedicado de gestión de pedidos todavía no está activo para este negocio. Mientras tanto,
              puedes consultar los pedidos que llegan por WhatsApp o Instagram directamente desde tu bandeja de{" "}
              <strong>Conversaciones</strong>.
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
