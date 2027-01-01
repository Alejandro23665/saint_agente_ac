/** Centro de control del agente y marco de navegación de sus secciones. */
import { useState } from "react";
import type { FormEvent } from "react";
import { Link, Navigate, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";

import { useRole } from "../auth/session";
import { ApiError } from "../api/client";
import { agentApi, makeAgentApi, type AgentCard } from "../api/agent";
import { profileLink, useProfileApi, useProfileId } from "../api/profileScope";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { StatusPill } from "../components/Feedback";
import { Icon } from "../components/Icon";
import type { IconName } from "../components/Icon";
import { useDashboardRefresh } from "../layout/dashboard";
import { useResource } from "../lib/useResource";

const CARDS: { to: string; title: string; icon: IconName }[] = [
  { to: "/agente/personalidad", title: "Personalidad", icon: "sliders" },
  { to: "/agente/contenido", title: "Conocimiento", icon: "book" },
  { to: "/agente/catalogo", title: "Catálogo", icon: "package" },
  { to: "/agente/intenciones", title: "Motivos de conversación", icon: "chat" },
];

export function AgentHub() {
  const { canEdit } = useRole();
  const refreshDashboard = useDashboardRefresh();
  const navigate = useNavigate();
  const profiles = useResource(agentApi.list);
  const [createOpen, setCreateOpen] = useState(false);
  const [newName, setNewName] = useState("");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState("");
  const [change, setChange] = useState<{ profile: AgentCard; previous: AgentCard | undefined } | null>(null);
  const active = profiles.data?.find((profile) => profile.is_active);

  async function createProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!newName.trim() || creating) return;
    setCreating(true);
    setCreateError("");
    try {
      const profile = await agentApi.create(newName.trim());
      navigate(profileLink("/agente/personalidad", profile.id));
    } catch (error) {
      setCreateError(error instanceof ApiError ? error.message : "No se pudo crear el agente.");
    } finally {
      setCreating(false);
    }
  }

  return (
    <main className="page agent-hub">
      <section className="agent-overview-hero">
        <div className="agent-overview-copy">
          <h1>Mi agente IA</h1>
          <p>Prepara agentes para distintas tareas y elige quién atiende a tus clientes.</p>
          {profiles.data && (
            <p className="agent-current-status">
              {active ? `${active.name} está atendiendo` : "La atención automática está pausada"}
            </p>
          )}
        </div>
      </section>

      <section className="agent-roster-section" aria-labelledby="agent-roster-title">
        <div className="agent-roster-heading">
          <h2 id="agent-roster-title">Tus agentes</h2>
          {canEdit && (
            <button type="button" className="btn btn-primary"
              onClick={() => { setCreateError(""); setCreateOpen(true); }}
              aria-expanded={createOpen}>
              <Icon name="plus" size={16} /> Crear agente
            </button>
          )}
        </div>
        {createOpen && (
          <form className="agent-create-form" onSubmit={createProfile}>
            <div>
              <h3>Nuevo agente</h3>
              <p>Empezará pausado y podrás configurarlo de inmediato.</p>
              {createError && <p className="agent-roster-error" role="alert">{createError}</p>}
            </div>
            <label htmlFor="agent-new-name">Nombre del agente</label>
            <input id="agent-new-name" autoFocus maxLength={80} value={newName}
              onChange={(event) => setNewName(event.target.value)} placeholder="Ej. Juan" />
            <div className="agent-create-actions">
              <button type="button" className="btn btn-secondary" disabled={creating}
                onClick={() => setCreateOpen(false)}>Cancelar</button>
              <button type="submit" className="btn btn-primary" disabled={!newName.trim() || creating}>
                {creating ? "Creando?" : "Crear y configurar"}
              </button>
            </div>
          </form>
        )}
        {profiles.error && (
          <p className="agent-roster-error" role="alert">
            {profiles.error} <button type="button" className="agent-roster-retry"
              onClick={() => void profiles.reload()}>Volver a cargar</button>
          </p>
        )}
        {profiles.loading && <p role="status">Cargando agentes?</p>}
        <div className="agent-roster-grid">
          {profiles.data?.map((profile) => (
            <article key={profile.id} className={`agent-profile-card${profile.is_active ? " is-active" : ""}`}>
              <div className="agent-profile-head">
                <span className="agent-profile-avatar"><Icon name="sparkles" size={20} /></span>
                <StatusPill tone={profile.is_active ? "success" : "muted"}>
                  {profile.is_active ? "En uso" : "Pausado"}
                </StatusPill>
              </div>
              <strong className="agent-profile-name">{profile.name}</strong>
              <div className="agent-profile-actions">
                <Link className="btn btn-secondary btn-small" to={profileLink("/agente/personalidad", profile.id)}>
                  {canEdit ? "Configurar" : "Ver perfil"}
                </Link>
                <Link className="btn btn-secondary btn-small"
                  to={profileLink("/agente/personalidad?prueba=1", profile.id)}>Probar</Link>
                {canEdit && (
                  <button type="button" className="btn btn-secondary btn-small"
                    onClick={() => setChange({ profile, previous: active })}>
                    {profile.is_active ? "Pausar" : "Activar"}
                  </button>
                )}
              </div>
            </article>
          ))}
        </div>
      </section>
      {change && (
        <ConfirmDialog title={`${change.profile.is_active ? "Pausar" : "Activar"} a ${change.profile.name}`}
          confirmLabel={change.profile.is_active ? "Pausar agente" : "Activar agente"}
          onClose={() => setChange(null)}
          onConfirm={async () => {
            try {
              if (change.profile.is_active) await agentApi.pause(change.profile.id);
              else await agentApi.activate(change.profile.id, change.previous?.id ?? null);
            } finally {
              await profiles.reload();
              refreshDashboard(["agent", "knowledge"]);
            }
          }}>
          {change.profile.is_active
            ? "Se detendrán las respuestas automáticas y el catálogo público seguirá disponible."
            : `${change.profile.name} atenderá los canales conectados.${change.previous ? ` ${change.previous.name} quedará pausado.` : ""} El enlace público del negocio mostrará el catálogo de ${change.profile.name}.`}
        </ConfirmDialog>
      )}
    </main>
  );
}

function AgentWorkspace({ profileId }: { profileId: string | null }) {
  const scopedApi = useProfileApi(makeAgentApi);
  const profile = useResource(scopedApi.get);
  const location = useLocation();
  if (!profileId && profile.data?.id) {
    return <Navigate replace to={profileLink(location.pathname + location.search, profile.data.id)} />;
  }
  return (
    <>
      <div className="account-back subnav-bar agent-subnav">
        <Link to="/agente" className="link-button back-link"><Icon name="arrowLeft" size={15} /> Tus agentes</Link>
        {profile.data && (
          <div className="agent-workspace-identity">
            <strong>{profile.data.name}</strong>
            <StatusPill tone={profile.data.is_active ? "success" : "muted"}>
              {profile.data.is_active ? "En uso" : "Pausado"}
            </StatusPill>
          </div>
        )}
        <nav className="subnav-pills" aria-label="Secciones del agente">
          {CARDS.map((card) => (
            <NavLink key={card.to} to={profileLink(card.to, profileId)}
              className={({ isActive }) => isActive ? "subnav-pill active" : "subnav-pill"}>
              <Icon name={card.icon} size={15} /> {card.title}
            </NavLink>
          ))}
        </nav>
      </div>
      {(profile.loading || profile.error)
        ? <p className="page" role={profile.error ? "alert" : "status"}>{profile.error || "Cargando perfil…"}</p>
        : <Outlet />}
    </>
  );
}

export function AgentFrame() {
  const location = useLocation();
  const profileId = useProfileId();
  if (location.pathname.replace(/\/$/, "") === "/agente") return <Outlet />;
  return <AgentWorkspace key={profileId ?? "default"} profileId={profileId} />;
}

export { AgentCatalog } from "./AgentCatalog";
