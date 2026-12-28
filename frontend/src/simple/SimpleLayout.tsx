/**
 * Layout principal de Saint (interfaz simple y limpia).
 *
 * Encabezado horizontal con navegación, negocio, notificaciones, perfil y cierre de sesión,
 * más barra inferior en móvil.
 */
import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";

import { initials, useAuth } from "../auth/session";
import { Icon } from "../components/Icon";
import { Logo } from "../components/Logo";
import { PageGuide } from "../components/PageGuide";
import { useSpace } from "./Workspace";
import { useDashboard, useInboxCounts } from "../layout/dashboard";
import "./simple.css";
import "./workspace.css";

export function SimpleLayout() {
  const { session, logout } = useAuth();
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
          : ["/", "Inicio"];
  const waiting = counts?.waiting ?? 0;
  const waConnected = Array.isArray(numbers) && numbers.some((n) => n.status === "open");
  const igConnected = Array.isArray(instagram) && instagram.some((a) => a.status === "open");
  const botPaused = tenant?.subscription?.bot_allowed === false;
  const alertCount = waiting + (botPaused ? 1 : 0);

  return (
    <div className="simple-shell" data-workspace={inInbox ? "inbox" : undefined}>
      <header className="simple-header">
        <div className="simple-header-inner">
          <div className="simple-brand-group">
            {isHome ? (
              <>
                <button type="button" className="btn-icon" aria-label="Abrir menú" onClick={() => find()}>
                  <Icon name="menu" />
                </button>
                <Link to="/" aria-label="Inicio de Saint" style={{ textDecoration: "none" }}>
                  <Logo width={76} />
                </Link>
              </>
            ) : (
              <Link to={parent[0]} className="pane-back" aria-label={"Volver a " + parent[1]}>
                <Icon name="arrowLeft" size={16} /> {parent[1]}
              </Link>
            )}
            <span className="simple-brand-divider" aria-hidden="true" />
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
                    <Link to="/consumo" className="simple-popover-item" onClick={() => setNotifOpen(false)}>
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

      <div className="simple-outlet">
        <Outlet />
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
        <NavLink to="/clientes" className={({ isActive }) => (isActive ? "active" : "")}>
          <Icon name="team" size={20} />
          <span>Clientes</span>
        </NavLink>
        <NavLink to="/agente/personalidad" className={({ isActive }) => (isActive ? "active" : "")}>
          <Icon name="bot" size={20} />
          <span>Mi agente</span>
        </NavLink>
        <NavLink to="/ajustes" className={({ isActive }) => (isActive ? "active" : "")}>
          <Icon name="user" size={20} />
          <span>Perfil</span>
        </NavLink>
      </nav>
    </div>
  );
}
