/**
 * Configurar cuenta: /cuenta. Una vista con cuatro tarjetas (Tu negocio, Horario y atención,
 * Configurar teléfono, Configurar Instagram); cada una abre su pantalla en /cuenta/....
 */
import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useSearchParams } from "react-router-dom";

import { agentApi } from "../api/agent";
import { instagramApi } from "../api/instagram";
import { teamApi } from "../api/team";
import type { InstagramAccount, InstagramPageChoice } from "../api/types";
import { useRole } from "../auth/session";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { BusinessSettings } from "../components/BusinessSettings";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { Spinner, StatusPill } from "../components/Feedback";
import { HoursEditor } from "../components/HoursEditor";
import { Icon } from "../components/Icon";
import type { IconName } from "../components/Icon";
import { useToast } from "../components/Toast";
import { useDashboard, useDashboardRefresh } from "../layout/dashboard";
import { shortDate } from "../lib/format";
import { NUMBER_STATUS, statusOf } from "../lib/status";
import { errorText, useResource } from "../lib/useResource";
import { Numbers } from "./Numbers";

const CARDS: { to: string; title: string; short: string; text: string; icon: IconName }[] = [
  { to: "/cuenta/negocio", title: "Tu negocio", short: "Negocio", text: "Nombre, sector, descripción, ubicación y zona horaria.", icon: "building" },
  { to: "/cuenta/horario", title: "Horario y atención", short: "Horario", text: "Los días y horas en que atiendes y el mensaje fuera de horario.", icon: "clock" },
  { to: "/cuenta/telefono", title: "Configurar teléfono", short: "Teléfono", text: "Los números de WhatsApp conectados y cómo agregar otro.", icon: "phone" },
  { to: "/cuenta/instagram", title: "Configurar Instagram*", short: "Instagram*", text: "La cuenta de Instagram del negocio (configuración asistida por nuestro equipo).", icon: "instagram" },
];

const EXTRA_CARDS: { to: string; title: string; text: string; icon: IconName }[] = [
  { to: "/equipo", title: "Equipo y permisos", text: "Miembros del negocio, invitaciones pendientes y roles.", icon: "team" },
  { to: "/consumo", title: "Consumo y estadísticas", text: "Mensajes procesados, respuestas de IA y actividad diaria.", icon: "chart" },
  { to: "/ajustes", title: "Tu perfil y seguridad", text: "Actualiza tu nombre y cambia tu contraseña de acceso.", icon: "shield" },
];

export function AccountHub() {
  const { hours, numbers, instagram } = useDashboard();
  const { canEdit } = useRole();
  const connected = numbers?.filter((n) => n.status === "open").length ?? 0;

  return (
    <main className="page">
      <div className="page-head">
        <h1>Configurar cuenta</h1>
        <p>Gestiona la información de tu negocio, horarios, canales conectados y accesos.</p>
      </div>

      <section className="hub-section" aria-label="Negocio y canales">
        <h2 className="hub-section-title">Negocio y canales</h2>
        <div className="account-cards">
          {CARDS.map((card) => {
            let badge: JSX.Element | null = null;
            if (card.to === "/cuenta/horario" && hours) {
              badge = (
                <StatusPill tone={hours.open_now ? "success" : "warn"} dot>
                  {hours.open_now ? "Abierto" : "Fuera de horario"}
                </StatusPill>
              );
            } else if (card.to === "/cuenta/instagram" && Array.isArray(instagram)) {
              const active = instagram.some(account => account.status === "open");
              badge = <StatusPill tone={active ? "success" : "muted"} dot>{active ? "Conectado" : "Pendiente"}</StatusPill>;
            } else if (card.to === "/cuenta/telefono" && numbers) {
              badge = (
                <StatusPill tone={connected > 0 ? "success" : "muted"} dot>
                  {connected > 0 ? `${connected} activo${connected > 1 ? "s" : ""}` : "Sin conectar"}
                </StatusPill>
              );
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
      </section>

      <section className="hub-section" aria-label="Administración y cuenta">
        <h2 className="hub-section-title">Administración y cuenta</h2>
        <div className="account-cards account-cards-3">
          {EXTRA_CARDS.filter(card => canEdit || card.to !== "/consumo").map((card) => (
            <Link key={card.to} to={card.to} className="account-card account-card-compact">
              <span className="account-card-icon" aria-hidden="true">
                <Icon name={card.icon} size={20} />
              </span>
              <span className="account-card-text">
                <strong>{card.title}</strong>
                <small>{card.text}</small>
              </span>
              <Icon name="chevronRight" size={18} className="account-card-chevron" />
            </Link>
          ))}
        </div>
      </section>
    </main>
  );
}

/** Marco de las pantallas internas: un enlace para volver a las tarjetas y navegación rápida. */
export function AccountFrame() {
  const inside = useLocation().pathname.replace(/\/$/, "") !== "/cuenta";
  return (
    <>
      {inside && (
        <div className="account-back subnav-bar">
          <Link to="/cuenta" className="link-button back-link">
            ← Configurar cuenta
          </Link>
          <nav className="subnav-pills" aria-label="Secciones de cuenta">
            {CARDS.map((c) => (
              <NavLink key={c.to} to={c.to} className={({ isActive }) => (isActive ? "subnav-pill active" : "subnav-pill")}>
                <Icon name={c.icon} size={15} />
                {c.short}
              </NavLink>
            ))}
          </nav>
        </div>
      )}
      <Outlet />
    </>
  );
}

export function AccountBusiness() {
  const tenant = useResource(teamApi.tenant);
  return (
    <main className="page">
      <div className="page-head">
        <h1>Tu negocio</h1>
        <p>Los datos con los que tu agente conoce el negocio.</p>
      </div>
      {tenant.error && !tenant.data && (
        <Alert kind="error" title="No pudimos cargar los datos del negocio">
          {tenant.error}{" "}
          <button type="button" className="link-button" onClick={() => void tenant.reload()}>
            Reintentar
          </button>
        </Alert>
      )}
      {tenant.loading ? (
        <div className="center-box">
          <Spinner label="Cargando los datos" size={28} />
        </div>
      ) : (
        tenant.data && (
          <BusinessSettings
            key={`${tenant.data.name}|${tenant.data.country_code}|${tenant.data.timezone}|${tenant.data.business_type}|${tenant.data.description}`}
            tenant={tenant.data}
            onSaved={tenant.setData}
          />
        )
      )}
    </main>
  );
}

export function AccountHours() {
  const refreshDashboard = useDashboardRefresh();
  const hours = useResource(agentApi.hours);
  return (
    <main className="page">
      <div className="page-head">
        <h1>Horario y atención</h1>
        <p>Cuándo atiende tu negocio. Fuera de horario el agente avisa a tus clientes.</p>
      </div>
      {hours.error && !hours.data && (
        <Alert kind="error" title="No pudimos cargar el horario">
          {hours.error}{" "}
          <button type="button" className="link-button" onClick={() => void hours.reload()}>
            Reintentar
          </button>
        </Alert>
      )}
      {hours.loading && (
        <div className="center-box">
          <Spinner label="Cargando el horario" size={28} />
        </div>
      )}
      {hours.data && (
        <HoursEditor
          key={JSON.stringify([hours.data.days, hours.data.after_hours_message])}
          hours={hours.data}
          save={agentApi.setHours}
          onSaved={(saved) => {
            hours.setData(saved);
            refreshDashboard(["hours"]);
          }}
        />
      )}
    </main>
  );
}

/** Los teléfonos registrados y agregar uno nuevo: es la pantalla de números de WhatsApp. */
export function AccountPhones() {
  return <Numbers />;
}

const INSTAGRAM_STEPS = [
  "Ten la cuenta de Instagram como profesional (de empresa o de creador).",
  "Pulsa «Conectar con Instagram» e inicia sesión con esa cuenta de Instagram.",
  "Acepta los permisos para que Saint lea y responda los mensajes directos.",
  "Escríbele un mensaje de prueba a la cuenta: la conversación aparecerá en la bandeja.",
];

/** Conectar la cuenta de Instagram del negocio (Instagram Login o por la Página de Facebook). */
export function AccountInstagram() {
  const accounts = useResource(instagramApi.list);
  const methods = useResource(instagramApi.methods);
  const location = useLocation();
  const [params, setParams] = useSearchParams();
  const toast = useToast();
  const { isOwner } = useRole();
  const [busy, setBusy] = useState<string | null>(null);
  const [choosing, setChoosing] = useState<InstagramPageChoice[] | null>(null);
  const [confirming, setConfirming] = useState<InstagramAccount | null>(null);

  const ok = params.get("ok") === "1";
  const error = params.get("error");
  const hashFacebook = location.hash.startsWith("#facebook=")
    ? decodeURIComponent(location.hash.slice("#facebook=".length))
    : null;
  const [facebookState, setFacebookState] = useState<string | null>(
    () => hashFacebook || params.get("facebook"),
  );

  function clearParams(...names: string[]) {
    const next = new URLSearchParams(params);
    for (const name of names) next.delete(name);
    setParams(next, { replace: true });
  }

  // Al volver de Meta: avisa del resultado y limpia la dirección.
  useEffect(() => {
    if (ok) toast.success("Instagram conectado");
    if (error) toast.error(error);
    if (ok || error) clearParams("ok", "error");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ok, error]);

  // Varias Páginas de Facebook: leer token de selección del fragmento (#facebook=...) y limpiar la URL.
  useEffect(() => {
    const incoming = hashFacebook || params.get("facebook");
    if (incoming && incoming !== facebookState) setFacebookState(incoming);
    if (location.hash.startsWith("#facebook=")) {
      window.history.replaceState(null, "", location.pathname + location.search);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [location.hash]);

  useEffect(() => {
    if (!facebookState) return;
    instagramApi
      .facebookPages(facebookState)
      .then(setChoosing)
      .catch((e: unknown) => toast.error(errorText(e)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [facebookState]);

  async function start(kind: "instagram" | "facebook") {
    setBusy(kind);
    try {
      const { url } =
        kind === "instagram" ? await instagramApi.connectUrl() : await instagramApi.facebookConnectUrl();
      window.location.assign(url);
    } catch (e) {
      toast.error(errorText(e));
      setBusy(null);
    }
  }

  async function choosePage(page: InstagramPageChoice) {
    if (!facebookState) return;
    setBusy(page.page_id);
    try {
      const account = await instagramApi.facebookFinish(facebookState, page.page_id);
      toast.success(`Conectado ${account.username ?? ""}`.trim());
      setChoosing(null);
      setFacebookState(null);
      clearParams("facebook");
      void accounts.reload();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(null);
    }
  }

  async function disconnect(account: InstagramAccount) {
    setBusy(account.id);
    try {
      await instagramApi.disconnect(account.id);
      toast.success("Instagram desconectado");
      setConfirming(null);
      void accounts.reload();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(null);
    }
  }

  return (
    <main className="page">
      <div className="page-head">
        <h1>Configurar Instagram*</h1>
        <p>La cuenta de Instagram con la que tu agente atiende los mensajes directos.</p>
      </div>

      <Alert kind="info" title="Acceso asistido por nuestro equipo">
        * El acceso a Instagram es únicamente asistido por nuestro equipo (a diferencia de WhatsApp, que puedes conectar
        con un simple código QR).
        <span style={{ display: "block", marginTop: 8 }}>
          <a
            href={`https://wa.me/584124053593?text=${encodeURIComponent("Hola, necesito asistencia para conectar mi cuenta de Instagram a Sainti.")}`}
            target="_blank"
            rel="noreferrer"
            className="btn btn-secondary btn-small"
          >
            Solicitar asistencia por WhatsApp
          </a>
        </span>
      </Alert>

      {choosing && (
        <section className="card" aria-labelledby="ig-elegir">
          <h2 id="ig-elegir">Elige la Página</h2>
          <p className="muted">Autorizaste varias Páginas. Elige de cuál es la cuenta de Instagram.</p>
          <ul className="account-list">
            {choosing.map((page) => (
              <li key={page.page_id}>
                <span className="account-card-icon" aria-hidden="true">
                  <Icon name="instagram" size={20} />
                </span>
                <span>
                  <strong>{page.page_name || page.page_id}</strong>
                  <small className="muted"> {page.ig_username}</small>
                </span>
                <Button small busy={busy === page.page_id} disabled={busy !== null} onClick={() => void choosePage(page)}>
                  Conectar
                </Button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {accounts.error && !accounts.data && (
        <Alert kind="error" title="No pudimos cargar las cuentas">
          {accounts.error}{" "}
          <button type="button" className="link-button" onClick={() => void accounts.reload()}>
            Reintentar
          </button>
        </Alert>
      )}
      {accounts.loading && (
        <div className="center-box">
          <Spinner label="Cargando las cuentas" size={28} />
        </div>
      )}

      {accounts.data && (
        <section className="card" aria-labelledby="ig-cuenta">
          <h2 id="ig-cuenta">{accounts.data.length > 0 ? "Cuenta configurada" : "Conectar una cuenta"}</h2>

          {accounts.data.length > 0 && (
            <ul className="account-list">
              {accounts.data.map((account) => {
                const status = statusOf(NUMBER_STATUS, account.status);
                const via =
                  account.connect_method === "facebook"
                    ? "Por la Página de Facebook"
                    : account.connect_method === "unified"
                      ? "Inicio de sesión unificado"
                      : "Inicio de sesión de Instagram";
                return (
                  <li key={account.id}>
                    <span className="account-card-icon" aria-hidden="true">
                      <Icon name="instagram" size={20} />
                    </span>
                    <span className="account-list-main">
                      <strong>{account.username ?? "Cuenta sin vincular"}</strong>
                      <small className="muted">
                        {" "}
                        {via}
                        {account.token_expires_at ? ` · vence el ${shortDate(account.token_expires_at)}` : ""}
                      </small>
                    </span>
                    <StatusPill tone={status.tone} dot>
                      {status.label}
                    </StatusPill>
                    {isOwner && (
                      <Button
                        small
                        variant="ghost"
                        className="danger-text"
                        disabled={busy !== null}
                        onClick={() => setConfirming(account)}
                      >
                        Desconectar
                      </Button>
                    )}
                  </li>
                );
              })}
            </ul>
          )}

          <div className="row">
            <Button icon="instagram" busy={busy === "instagram"} disabled={busy !== null} onClick={() => void start("instagram")}>
              Conectar con Instagram
            </Button>
            {/* Si Saint no configuró Facebook Login (META_APP_ID/SECRET), no se ofrece. Mientras
                carga, o si falla la consulta, se muestra igual: la API vuelve a comprobarlo. */}
            {methods.data?.facebook !== false && (
              <Button
                variant="secondary"
                icon="link"
                busy={busy === "facebook"}
                disabled={busy !== null}
                onClick={() => void start("facebook")}
              >
                Conectar con Facebook
              </Button>
            )}
          </div>

          {accounts.data.length === 0 && (
            <ol className="account-steps">
              {INSTAGRAM_STEPS.map((step) => (
                <li key={step}>{step}</li>
              ))}
            </ol>
          )}
        </section>
      )}

      {confirming && (
        <ConfirmDialog
          title="Desconectar Instagram"
          confirmLabel="Desconectar"
          danger
          onClose={() => setConfirming(null)}
          onConfirm={() => disconnect(confirming)}
        >
          Saint dejará de responder los mensajes de {confirming.username ?? "esta cuenta"}. Podrás volver a
          conectarla cuando quieras.
        </ConfirmDialog>
      )}
    </main>
  );
}
