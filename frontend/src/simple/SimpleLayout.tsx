import { Rail } from "./Rail";
import { BusinessContext } from "./BusinessContext";
import { Package, Grid2X2 } from "lucide-react";
import { recordActivation } from "../landing/conversion";
import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";

import { initials, useAuth, useRole } from "../auth/session";
import { Icon } from "../components/Icon";
import { Logo } from "../components/Logo";
import { PageGuide } from "../components/PageGuide";
import { readKey, remember, useSpace } from "./Workspace";
import { useDashboard, useInboxCounts } from "../layout/dashboard";
import "./simple.css";
import "./workspace.css";
import "./studio.css";
import "./home.css";
import "./conversations.css";
import "./agent.css";

export function SimpleLayout() {
  const { canEdit } = useRole();
  const { session, logout } = useAuth();
  const [collapsed, setCollapsed] = useState(() => readKey("saint:rail") === "closed");
  const { find, look } = useSpace();
  const { pathname } = useLocation();
  const { numbers, instagram, tenant } = useDashboard();
  const counts = useInboxCounts();

  const [notifOpen, setNotifOpen] = useState(false);
  const notifRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!notifOpen) return;
    const onClose = (event: MouseEvent | KeyboardEvent) => {
      if (
        event instanceof KeyboardEvent ? event.key === "Escape" : !notifRef.current?.contains(event.target as Node)
      ) {
        setNotifOpen(false);
      }
    };
    document.addEventListener("mousedown", onClose);
    document.addEventListener("keydown", onClose);
    return () => {
      document.removeEventListener("mousedown", onClose);
      document.removeEventListener("keydown", onClose);
    };
  }, [notifOpen]);

  useEffect(() => {
    const id = session?.active_tenant?.id;
    if (!id || tenant?.id !== id) return;
    const connected = [numbers, instagram].some(rows => Array.isArray(rows) && rows.some(row => row.status === "open"));
    const subscription = tenant.subscription;
    recordActivation(id, connected, subscription?.ai_replies_used ?? 0,
      subscription?.subscription_status === "active" && !!subscription.paid_until);
  }, [session?.active_tenant?.id, numbers, instagram, tenant]);

  if (!session?.active_tenant) return null;

  const inInbox = /^\/(bandeja|historial)(\/|$)/.test(pathname);
  const isHome = pathname === "/" || pathname === "";
  const parent = pathname.startsWith("/agente/catalogo/")
    ? ["/agente/catalogo", "Catálogo"]
    : pathname.startsWith("/agente/")
      ? ["/agente", "Mi agente"]
      : pathname.startsWith("/cuenta/")
        ? ["/cuenta", "Cuenta"]
        : pathname.startsWith("/clientes/")
          ? ["/clientes", "Clientes"]
          : null;
  const waiting = counts?.waiting ?? 0;
  const waConnected = Array.isArray(numbers) && numbers.some((n) => n.status === "open");
  const igConnected = Array.isArray(instagram) && instagram.some((a) => a.status === "open");
  const botPaused = tenant?.subscription?.bot_allowed === false;
  const alertCount = waiting + (botPaused ? 1 : 0);

  return (
    <div className="simple-shell studio" data-compact={collapsed || undefined} data-workspace={inInbox ? "inbox" : undefined}>
      <Rail collapsed={collapsed} waiting={waiting} toggle={() => { remember("saint:rail", collapsed ? "open" : "closed"); setCollapsed(!collapsed); }} />
      <header className="simple-header">
        <div className="simple-header-inner">
          <div className="simple-brand-group">
            {isHome ? (
              <>
                <button type="button" className="btn-icon" aria-label="Abrir menú" onClick={() => find()}>
                  <Icon name="menu" />
                </button>
                <Link to="/" aria-label="Inicio de Saint" className="header-wordmark" style={{ textDecoration: "none" }}>
                  <Logo width={76} />
                </Link>
              </>
            ) : parent && (
              <Link to={parent[0]} className="pane-back" aria-label={"Volver a " + parent[1]}>
                <Icon name="arrowLeft" size={16} /> {parent[1]}
              </Link>
            )}
            {(isHome || parent) && <span className="simple-brand-divider" aria-hidden="true" />}
            {session.tenants.length > 1 ? (
              <Link to="/elegir-negocio" className="simple-biz-name">
                {session.active_tenant.name}
                <Icon name="chevronDown" size={14} />
              </Link>
            ) : (
              <span className="simple-biz-name">{session.active_tenant.name}</span>
            )}
          </div>
          {!isHome && (
            <button className="global-find" onClick={() => find()} aria-label="Buscar o preguntarle a Saint">
              <Icon name="search" size={17} />
              <span>Buscar o preguntarle a Saint…</span>
              <kbd>Ctrl K</kbd>
            </button>
          )}

          <div className="simple-header-actions" data-tour="header">
            {session.user.is_platform_admin && (
              <Link
                to="/admin"
                className="simple-mode-pill"
                title="Panel Superadmin"
                style={{ textDecoration: "none" }}
              >
                <Icon name="shield" size={15} />
                <span>Admin</span>
              </Link>
            )}

            <div className="simple-popover-wrap" ref={notifRef}>
              <button
                type="button"
                className="simple-icon-btn"
                aria-label="Notificaciones"
                aria-expanded={notifOpen}
                onClick={() => setNotifOpen((v) => !v)}
              >
                <Icon name="bell" size={18} />
                {alertCount > 0 && <span className="simple-notif-badge">{alertCount}</span>}
              </button>
              {notifOpen && (
                <div className="simple-popover" role="region" aria-label="Notificaciones">
                  <h3>Notificaciones</h3>
                  <Link to="/bandeja" className="simple-popover-item" onClick={() => setNotifOpen(false)}>
                    <span>
                      {waiting > 0
                        ? `${waiting} conversaciones esperan respuesta`
                        : "Sin conversaciones pendientes"}
                    </span>
                    <Icon name="chevronRight" size={15} />
                  </Link>
                  <Link to="/cuenta/telefono" className="simple-popover-item" onClick={() => setNotifOpen(false)}>
                    <span>
                      {waConnected || igConnected
                        ? "Canales conectados y activos"
                        : "Conecta WhatsApp o Instagram"}
                    </span>
                    <Icon name="chevronRight" size={15} />
                  </Link>
                  {botPaused && (
                    <Link to={canEdit ? "/consumo" : "/cuenta"} className="simple-popover-item" onClick={() => setNotifOpen(false)}>
                      <span>El agente IA está en pausa (ver plan)</span>
                      <Icon name="alertTriangle" size={15} />
                    </Link>
                  )}
                </div>
              )}
            </div>

            <Link to="/ajustes" className="simple-avatar-btn" title={`${session.user.full_name} · Perfil`}>
              {look.photo ? (
                <img className="profile-photo" src={look.photo} alt="" />
              ) : (
                <span className="simple-avatar-circle">{initials(session.user.full_name)}</span>
              )}
              <span className="simple-avatar-name">{session.user.full_name.split(" ")[0]}</span>
            </Link>

            <button
              type="button"
              className="simple-icon-btn"
              aria-label="Cerrar sesión"
              title="Cerrar sesión"
              onClick={() => void logout()}
            >
              <Icon name="logout" size={17} />
            </button>
          </div>
        </div>
      </header>

      <div className="simple-outlet" data-context-view={!isHome && !inInbox ? "" : undefined}>
        <BusinessContext><Outlet /></BusinessContext>
      </div>

      <PageGuide />

      <nav className="simple-bottom-nav" aria-label="Navegación rápida">
        <NavLink to="/" end className={({ isActive }) => (isActive ? "active" : "")}>
          <Icon name="home" size={20} />
          <span>Inicio</span>
        </NavLink>
        <NavLink to="/bandeja" className={({ isActive }) => (isActive ? "active" : "")}>
          <Icon name="chat" size={20} />
          <span>Chats</span>
        </NavLink>
        <NavLink to="/pedidos"><Package size={20} /><span>Pedidos</span></NavLink>
        <button type="button" onClick={() => find()}><Grid2X2 size={20} /><span>Más</span></button>
      </nav>
    </div>
  );
}
