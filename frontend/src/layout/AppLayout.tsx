import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";

import { initials, ROLE_NAMES, useAuth } from "../auth/session";
import { Icon } from "../components/Icon";
import type { IconName } from "../components/Icon";
import { Logo } from "../components/Logo";
import { DashboardProvider, useDashboard, useInboxCounts } from "./dashboard";

interface Section {
  to: string;
  label: string;
  short: string;
  icon: IconName;
}

export const SECTIONS: Section[] = [
  { to: "/", label: "Inicio", short: "Inicio", icon: "home" },
  { to: "/bandeja", label: "Conversaciones", short: "Chats", icon: "chat" },
  { to: "/agente", label: "Agente", short: "Agente", icon: "bot" },
  { to: "/consumo", label: "Consumo", short: "Consumo", icon: "chart" },
  { to: "/cuenta", label: "Configurar cuenta", short: "Cuenta", icon: "settings" },
  // Configurar cuenta va siempre al final: las secciones nuevas se agregan antes.
];

const MOBILE_SECTIONS = SECTIONS.filter((s) => s.to !== "/consumo");

function navClass({ isActive }: { isActive: boolean }) {
  return isActive ? "nav-link active" : "nav-link";
}

function BusinessSwitcher() {
  const { session, selectTenant } = useAuth();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent | KeyboardEvent) => {
      if (event instanceof KeyboardEvent ? event.key === "Escape" : !box.current?.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);

  if (!session?.active_tenant) return null;
  const active = session.active_tenant;
  const several = session.tenants.length > 1;

  return (
    <div className="switcher" ref={box}>
      <button
        type="button"
        className="switcher-button"
        aria-haspopup={several ? "true" : undefined}
        aria-expanded={several ? open : undefined}
        aria-label={several ? `Negocio: ${active.name}. Cambiar de negocio` : `Negocio: ${active.name}`}
        onClick={() => several && setOpen((v) => !v)}
        disabled={!several}
      >
        <span className="avatar avatar-sm avatar-brand">{initials(active.name)}</span>
        <span className="switcher-name">{active.name}</span>
        {several && <Icon name="chevronDown" size={16} />}
      </button>
      {open && (
        <ul className="switcher-menu">
          {session.tenants.map((tenant) => (
            <li key={tenant.id}>
              <button
                type="button"
                aria-current={tenant.id === active.id ? "true" : undefined}
                onClick={() => {
                  setOpen(false);
                  if (tenant.id !== active.id) void selectTenant(tenant.id);
                }}
              >
                <span className="avatar avatar-sm">{initials(tenant.name)}</span>
                <span>
                  <strong>{tenant.name}</strong>
                  <small>{ROLE_NAMES[tenant.role] ?? tenant.role}</small>
                </span>
                {tenant.id === active.id && <Icon name="check" size={16} className="switcher-check" />}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function StatusPills() {
  const { numbers, instagram, hours, agent, tenant, realtimeStatus } = useDashboard();
  const waConnected = numbers?.some((n) => n.status === "open") ?? false;
  const igConnected = instagram?.some((a) => a.status === "open") ?? false;
  const connected = waConnected || igConnected;
  const channelsLoaded = numbers !== null || instagram !== null;
  const sub = tenant?.subscription;
  return (
    <div className="topbar-status">
      {realtimeStatus === "reconnecting" && (
        <span className="pill pill-warn" role="status" title="Se perdió la conexión en tiempo real">
          <span className="dot dot-warn" />
          Reconectando…
        </span>
      )}
      {sub?.effective_status === "demo" && (
        <span className="pill pill-ice" title="Periodo de prueba activo">
          <Icon name="clock" size={13} />
          Demo
          {sub.days_left !== null ? ` · ${sub.days_left}d` : ""}
          {sub.demo_ai_limit > 0 ? ` · ${sub.ai_replies_used}/${sub.demo_ai_limit} IA` : ""}
        </span>
      )}
      {agent?.name && (
        <Link to="/agente/personalidad" className="topbar-agent" title={`Agente: ${agent.name}`}>
          <Icon name="bot" size={14} />
          <span>{agent.name}</span>
        </Link>
      )}
      {channelsLoaded && (
        <span className={connected ? "pill pill-ice" : "pill pill-muted"}>
          <span className={connected ? "dot dot-live" : "dot dot-off"} />
          {connected ? "Agente IA activo" : "Sin canales conectados"}
        </span>
      )}
      {hours && (
        <span className={hours.open_now ? "pill pill-success pill-open" : "pill pill-warn pill-open"}>
          <span className={hours.open_now ? "dot dot-success" : "dot dot-warn"} />
          {hours.open_now ? "Abierto ahora" : "Fuera de horario"}
        </span>
      )}
    </div>
  );
}

function BillingBanner() {
  const { tenant } = useDashboard();
  const sub = tenant?.subscription;
  if (!sub || sub.bot_allowed) return null;

  const message =
    sub.effective_status === "demo_expired"
      ? "Tu periodo de prueba gratuita terminó. El agente IA está en pausa, pero tus mensajes siguen llegando a la bandeja."
      : sub.effective_status === "demo_limit_reached"
        ? `Alcanzaste el límite de ${sub.demo_ai_limit} respuestas IA de tu Demo. El agente IA está en pausa hasta activar tu plan.`
        : sub.effective_status === "past_due"
          ? "Tu plan venció. El agente IA está en pausa hasta registrar la renovación; tus mensajes siguen llegando."
          : "Tu cuenta está pausada por pago pendiente. El agente IA no responderá hasta reactivarla.";

  return (
    <div className="billing-banner" role="alert">
      <div className="billing-banner-copy">
        <Icon name="alertTriangle" size={18} />
        <span>{message}</span>
      </div>
      {sub.billing_contact_url && (
        <a
          href={sub.billing_contact_url}
          target="_blank"
          rel="noreferrer"
          className="btn btn-primary btn-small"
        >
          Activar plan
        </a>
      )}
    </div>
  );
}

function Shell() {
  const { session, logout } = useAuth();
  const { pathname } = useLocation();
  const counts = useInboxCounts();
  const [moreOpen, setMoreOpen] = useState(false);
  const moreRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!moreOpen) return;
    const onClose = (event: MouseEvent | KeyboardEvent) => {
      if (event instanceof KeyboardEvent) {
        if (event.key === "Escape") setMoreOpen(false);
        return;
      }
      const target = event.target as HTMLElement | null;
      if (!moreRef.current?.contains(target) && !target?.closest("[aria-controls='mas']")) {
        setMoreOpen(false);
      }
    };
    document.addEventListener("mousedown", onClose);
    document.addEventListener("keydown", onClose);
    return () => {
      document.removeEventListener("mousedown", onClose);
      document.removeEventListener("keydown", onClose);
    };
  }, [moreOpen]);
  // El menú lateral se puede ocultar (queda solo con los iconos); se recuerda en el navegador.
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return localStorage.getItem("saint.sidebar") === "hidden";
    } catch {
      return false;
    }
  });
  if (!session?.active_tenant) return null;
  const role = ROLE_NAMES[session.active_tenant.role] ?? session.active_tenant.role;

  function toggleSidebar() {
    setCollapsed((current) => {
      const next = !current;
      try {
        localStorage.setItem("saint.sidebar", next ? "hidden" : "shown");
      } catch {
        // Sin almacenamiento: solo no se recuerda entre visitas.
      }
      return next;
    });
  }

  return (
    <div className="shell" data-collapsed={collapsed ? "true" : "false"}>
      <nav className="sidebar" aria-label="Menú del panel">
        <div className="sidebar-brand">
          <Logo width={120} />
          <span className="sidebar-mark" aria-hidden="true">
            <img src="/favicon.png" alt="" width={28} height={28} />
          </span>
        </div>

        <div className="sidebar-group">
          <span className="sidebar-label" aria-hidden="true">
            Plataforma
          </span>
          <ul className="nav">
            {SECTIONS.map((s) => {
              const showBadge = s.to === "/bandeja" && (counts?.waiting ?? 0) > 0;
              return (
                <li key={s.to}>
                  <NavLink
                    to={s.to}
                    end={s.to === "/"}
                    title={s.label}
                    className={({ isActive }) =>
                      navClass({ isActive: isActive || (s.to === "/bandeja" && pathname.startsWith("/historial")) })
                    }
                  >
                    <Icon name={s.icon} size={18} />
                    <span>{s.label}</span>
                    {showBadge && <span className="nav-badge">{counts!.waiting}</span>}
                  </NavLink>
                </li>
              );
            })}
          </ul>
        </div>

        <div className="sidebar-foot">
          {session.user.is_platform_admin && (
            <NavLink to="/admin" title="Panel Superadmin" className={navClass}>
              <Icon name="shield" size={18} />
              <span>Panel Superadmin</span>
            </NavLink>
          )}
          <div className="me">
            <Link to="/ajustes" className="me-link" title={`${session.user.full_name} · ${role}`}>
              <span className="avatar avatar-sm">{initials(session.user.full_name)}</span>
              <span className="me-info">
                <strong>{session.user.full_name}</strong>
                <small>{role}</small>
              </span>
            </Link>
            <button
              type="button"
              className="btn-icon me-logout"
              aria-label="Cerrar sesión"
              title="Cerrar sesión"
              onClick={() => void logout()}
            >
              <Icon name="logout" size={17} />
            </button>
          </div>
        </div>
      </nav>

      <div className="content">
        <header className="topbar">
          <button
            type="button"
            className="btn-icon topbar-toggle"
            aria-label={collapsed ? "Mostrar el menú" : "Ocultar el menú"}
            aria-pressed={collapsed}
            title={collapsed ? "Mostrar el menú" : "Ocultar el menú"}
            onClick={toggleSidebar}
          >
            <Icon name="panel" size={18} />
          </button>
          <span className="topbar-logo">
            <Logo width={92} />
          </span>
          <BusinessSwitcher />
          <StatusPills />
        </header>
        <BillingBanner />
        <Outlet />
      </div>

      <nav className="bottom-nav" aria-label="Menú del panel">
        {MOBILE_SECTIONS.map((s) => {
          const showBadge = s.to === "/bandeja" && (counts?.waiting ?? 0) > 0;
          return (
            <NavLink
              key={s.to}
              to={s.to}
              end={s.to === "/"}
              className={({ isActive }) =>
                isActive || (s.to === "/bandeja" && pathname.startsWith("/historial")) ? "active" : ""
              }
              onClick={() => setMoreOpen(false)}
            >
              <span className="bottom-nav-icon">
                <Icon name={s.icon} size={20} />
                {showBadge && <span className="bottom-nav-dot" aria-hidden="true" />}
              </span>
              {s.short}
            </NavLink>
          );
        })}
        <button type="button" aria-expanded={moreOpen} aria-controls="mas" onClick={() => setMoreOpen((v) => !v)}>
          <Icon name="more" size={20} />
          Más
        </button>
      </nav>
      <div id="mas" ref={moreRef} className="more-sheet" data-open={moreOpen}>
        {session.user.is_platform_admin && (
          <>
            <Link to="/admin" className="nav-link" onClick={() => setMoreOpen(false)}>
              <Icon name="shield" size={18} />
              <span>Panel Superadmin</span>
            </Link>
            <Link to="/admin/enlaces" className="nav-link" onClick={() => setMoreOpen(false)}>
              <Icon name="link" size={18} />
              <span>Enlaces de registro</span>
            </Link>
          </>
        )}
        <Link to="/equipo" className="nav-link" onClick={() => setMoreOpen(false)}>
          <Icon name="team" size={18} />
          <span>Equipo</span>
        </Link>
        <Link to="/consumo" className="nav-link" onClick={() => setMoreOpen(false)}>
          <Icon name="chart" size={18} />
          <span>Consumo</span>
        </Link>
        <Link to="/ajustes" className="nav-link" onClick={() => setMoreOpen(false)}>
          <Icon name="user" size={18} />
          <span>Mi perfil y seguridad</span>
        </Link>
        <button type="button" className="nav-link link-button danger-text" onClick={() => void logout()}>
          <Icon name="logout" size={18} />
          <span>Cerrar sesión ({session.user.full_name})</span>
        </button>
      </div>
    </div>
  );
}

export function AppLayout() {
  const { session } = useAuth();
  if (!session?.active_tenant) return null;
  return (
    <DashboardProvider tenantId={session.active_tenant.id}>
      <Shell />
    </DashboardProvider>
  );
}
