/**
 * Agente: /agente. Tres tarjetas: Personalidad (cómo se comporta), Contenido (lo que sabe:
 * PDF, texto e imágenes) y Catálogo (productos y servicios del cliente).
 */
import { useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";

import { useAuth } from "../auth/session";

import { StatusPill } from "../components/Feedback";
import { Icon } from "../components/Icon";
import type { IconName } from "../components/Icon";
import { useDashboard } from "../layout/dashboard";

const CARDS: { to: string; title: string; text: string; icon: IconName }[] = [
  {
    to: "/agente/personalidad",
    title: "Personalidad",
    text: "Cambia cómo habla y se comporta tu agente: nombre, tono e instrucciones.",
    icon: "sliders",
  },
  {
    to: "/agente/contenido",
    title: "Contenido",
    text: "Sube PDF, textos e imágenes para que el agente responda con la información de tu negocio.",
    icon: "book",
  },
  {
    to: "/agente/catalogo",
    title: "Catálogo",
    text: "Conecta la base de datos del cliente, sube su catálogo en PDF o créalo aquí.",
    icon: "package",
  },
  {
    to: "/agente/intenciones",
    title: "Intenciones",
    text: "Configura la clasificación de las conversaciones.",
    icon: "chat",
  },
];

export function AgentHub() {
  const { agent, knowledge } = useDashboard();
  const readyDocs = knowledge?.filter((k) => k.status === "ready").length ?? 0;

  return (
    <main className="page">
      <div className="page-head">
        <h1>Agente</h1>
        <p>Configura la identidad, el conocimiento y el catálogo que utiliza tu agente de IA.</p>
      </div>
      <div className="account-cards">
        {CARDS.map((card) => {
          let badge: JSX.Element | null = null;
          if (card.to === "/agente/personalidad" && agent) {
            badge = <StatusPill tone="ice">Versión {agent.version}</StatusPill>;
          } else if (card.to === "/agente/contenido" && knowledge) {
            badge = (
              <StatusPill tone={readyDocs > 0 ? "success" : "muted"}>
                {readyDocs > 0 ? `${readyDocs} listos` : "Sin documentos"}
              </StatusPill>
            );
          } else if (card.to === "/agente/catalogo") {
            badge = <StatusPill tone="muted">3 modos activos</StatusPill>;
          }

          return (
            <Link key={card.to} to={card.to} className="account-card">
              <span className="account-card-icon" aria-hidden="true">
                <Icon name={card.icon} size={22} />
              </span>
              <span className="account-card-text">
                <span className="account-card-title-row">
                  <strong>{card.title}</strong>
                  {badge}
                </span>
                <small>{card.text}</small>
              </span>
              <Icon name="chevronRight" size={18} className="account-card-chevron" />
            </Link>
          );
        })}
      </div>
    </main>
  );
}

/** Marco de las pantallas internas: enlace para volver y navegación rápida entre secciones. */
export function AgentFrame() {
  const inside = useLocation().pathname.replace(/\/$/, "") !== "/agente";
  return (
    <>
      {inside && (
        <div className="account-back subnav-bar">
          <Link to="/agente" className="link-button back-link">
            ← Agente
          </Link>
          <nav className="subnav-pills" aria-label="Secciones del agente">
            {CARDS.map((c) => (
              <NavLink key={c.to} to={c.to} className={({ isActive }) => (isActive ? "subnav-pill active" : "subnav-pill")}>
                <Icon name={c.icon} size={15} />
                {c.title}
              </NavLink>
            ))}
          </nav>
        </div>
      )}
      <Outlet />
    </>
  );
}

const MODES: { icon: IconName; title: string; text: string; action?: { to: string; label: string } }[] = [
  {
    icon: "fileText",
    title: "Catálogo en PDF",
    text: "Sube el catálogo completo del cliente en PDF. Se lee, se parte en fragmentos y el agente lo consulta para responder sobre productos y precios.",
    action: { to: "/agente/contenido", label: "Subir el PDF" },
  },
  {
    icon: "database",
    title: "Base de datos del cliente",
    text: "Conecta (solo lectura) la base de datos o el sistema del cliente para que el agente consulte productos, precios y existencias en vivo.",
    action: { to: "/agente/catalogo/fuentes", label: "Conectar base de datos" },
  },
  {
    icon: "edit",
    title: "Crear el catálogo",
    text: "Para quien no tiene catálogo: crea y edita aquí los productos o servicios, con precio, existencias y descripción.",
    action: { to: "/agente/catalogo/crear", label: "Crear con chat" },
  },
];

export function AgentCatalog() {
  const { session } = useAuth();
  const [copied, setCopied] = useState(false);
  const slug = session?.active_tenant?.slug;
  const publicUrl = slug ? `${window.location.origin}/c/${slug}` : "";

  const copyLink = async () => {
    if (!publicUrl) return;
    try {
      await navigator.clipboard.writeText(publicUrl);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2500);
    } catch {
      setCopied(false);
    }
  };

  return (
    <main className="page">
      <div className="page-head">
        <h1>Catálogo</h1>
        <p>Cada cliente es distinto: elige la forma que le sirva para que el agente conozca sus productos y servicios.</p>
      </div>
      {slug && (
        <section className="card" style={{ marginBottom: "1rem", display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: "0.75rem" }}>
          <div>
            <strong>Catálogo web público compartible</strong>
            <p className="muted" style={{ margin: "0.2rem 0 0" }}>
              Comparte este enlace en tu bio de Instagram o WhatsApp: <code>{publicUrl}</code>
            </p>
          </div>
          <div className="row" style={{ gap: "0.5rem" }}>
            <button type="button" className="btn btn-secondary btn-small" onClick={() => void copyLink()}>
              {copied ? "Enlace copiado" : "Copiar enlace"}
            </button>
            <a href={`/c/${slug}`} target="_blank" rel="noreferrer" className="btn btn-primary btn-small">
              Ver catálogo público
            </a>
          </div>
        </section>
      )}
      <div className="catalog-modes">
        {MODES.map((mode) => (
          <section key={mode.title} className="card catalog-mode" aria-label={mode.title}>
            <div className="catalog-mode-head">
              <span className="account-card-icon" aria-hidden="true">
                <Icon name={mode.icon} size={22} />
              </span>
              {!mode.action && <span className="pill pill-muted">Próximamente</span>}
            </div>
            <h2>{mode.title}</h2>
            <p className="muted">{mode.text}</p>
            {mode.action && (
              <Link to={mode.action.to} className="btn btn-primary btn-small">
                <Icon name="upload" size={16} />
                {mode.action.label}
              </Link>
            )}
          </section>
        ))}
      </div>
    </main>
  );
}
