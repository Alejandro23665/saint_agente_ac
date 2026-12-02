import { Link } from "react-router-dom";

import { useAuth } from "../auth/session";
import { Alert } from "../components/Alert";
import { StatusPill } from "../components/Feedback";
import { Icon } from "../components/Icon";
import type { IconName } from "../components/Icon";
import { useDashboard, useInboxCounts } from "../layout/dashboard";
import { phone, plural, timeAgo } from "../lib/format";
import { NUMBER_STATUS, statusOf } from "../lib/status";

function Count({ value }: { value: number | undefined }) {
  if (value === undefined) return <span className="skeleton" aria-label="Cargando" />;
  return <strong>{value.toLocaleString("es")}</strong>;
}

function Stat({
  label,
  value,
  icon,
  highlight,
  to = "/bandeja",
}: {
  label: string;
  value?: number;
  icon: IconName;
  highlight?: boolean;
  to?: string;
}) {
  return (
    <Link to={to} className={highlight ? "stat stat-highlight" : "stat"}>
      <span className="stat-top">
        <span className="stat-label">{label}</span>
        <span className="stat-icon" aria-hidden="true">
          <Icon name={icon} size={17} />
        </span>
      </span>
      <Count value={value} />
    </Link>
  );
}

interface Step {
  text: string;
  done: boolean;
  action: string;
  to: string;
}

export function Home() {
  const { session } = useAuth();
  const data = useDashboard();
  const counts = useInboxCounts();
  if (!session?.active_tenant) return null;
  const tenant = session.active_tenant;
  const firstName = session.user.full_name.split(" ")[0];

  const connectedWa = data.numbers?.filter((n) => n.status === "open").length ?? 0;
  const connectedIg = data.instagram?.filter((a) => a.status === "open").length ?? 0;
  const hasChannel = connectedWa > 0 || connectedIg > 0;
  const channelSummary = (() => {
    if (data.numbers === null && data.instagram === null) return "—";
    const parts: string[] = [];
    if (connectedWa > 0) parts.push(`${connectedWa} WhatsApp`);
    if (connectedIg > 0) parts.push(`${connectedIg} Instagram`);
    return parts.length > 0 ? parts.join(" · ") : "Sin conectar";
  })();

  const steps: Step[] = [
    {
      text: "Conecta tu WhatsApp o Instagram",
      done: hasChannel,
      action: "Conectar",
      to: "/numeros",
    },
    {
      text: "Revisa lo que dice tu agente",
      done: (data.agent?.version ?? 1) > 1,
      action: "Revisar",
      to: "/agente/personalidad",
    },
    {
      text: "Sube lo que el bot debe saber: horarios, productos, precios",
      done: data.knowledge?.some((k) => k.status === "ready") ?? false,
      action: "Subir",
      to: "/agente/contenido",
    },
    {
      text: "Invita a tu equipo para atender juntos",
      done: (data.members?.length ?? 0) > 1,
      action: "Invitar",
      to: "/equipo",
    },
  ];
  const doneCount = steps.filter((s) => s.done).length;
  const progressPct = Math.round((doneCount / steps.length) * 100);
  const number = data.numbers?.[0];
  const firstIg = data.instagram?.find((a) => a.status === "open") ?? data.instagram?.[0];
  const status = number ? statusOf(NUMBER_STATUS, number.status) : null;
  const readyDocs = data.knowledge?.filter((k) => k.status === "ready").length ?? 0;
  const totalDocs = data.knowledge?.length ?? 0;

  return (
    <main className="page">
      <div className="page-head page-head-row">
        <div>
          <h1>Hola, {firstName}</h1>
          <p>Así va {tenant.name} hoy. Los números se actualizan en tiempo real.</p>
        </div>
        <div className="row">
          <Link to="/bandeja" className="btn btn-primary btn-small">
            <Icon name="chat" size={16} />
            Ir a conversaciones
          </Link>
        </div>
      </div>

      {data.failed && (
        <Alert kind="warn" title="No pudimos cargar todo">
          Algunos datos no llegaron. Se volverán a pedir solos en cuanto haya conexión.
        </Alert>
      )}

      <section className="stats" aria-label="Resumen de la bandeja">
        <Stat label="Conversaciones abiertas" value={counts?.open} icon="inbox" />
        <Stat label="Esperan respuesta" value={counts?.waiting} icon="clock" highlight />
        <Stat label="Las atiende una persona" value={counts?.human} icon="userCheck" to="/bandeja?mode=human" />
        <Stat label="Asignadas a mí" value={counts?.mine} icon="user" to="/bandeja?mine=1" />
      </section>

      <div className="home-grid">
        <div className="home-col-main">
          <section className="card steps-card">
            <div className="card-head">
              <div>
                <h2>Primeros pasos</h2>
                <p className="muted card-sub">Completa la configuración base para aprovechar al máximo tu agente.</p>
              </div>
              <span className="pill pill-ice">
                {doneCount} de {steps.length} listos
              </span>
            </div>
            <div className="progress-track" aria-hidden="true">
              <div className="progress-fill" style={{ width: `${progressPct}%` }} />
            </div>
            <ol className="steps">
              {steps.map((step, index) => (
                <li key={step.to} className={step.done ? "step step-done" : "step"}>
                  <span className="step-mark">{step.done ? <Icon name="check" size={14} /> : index + 1}</span>
                  <span className="step-text">{step.text}</span>
                  {step.done ? (
                    <span className="step-ok">
                      <Icon name="checkCircle" size={15} />
                      Listo
                    </span>
                  ) : (
                    <Link to={step.to} className="step-action">
                      {step.action}
                      <Icon name="chevronRight" size={15} />
                    </Link>
                  )}
                </li>
              ))}
            </ol>
          </section>

          <section className="card">
            <div className="card-head">
              <h2>Recursos y operación</h2>
            </div>
            <div className="resource-grid">
              <Link to="/agente/contenido" className="resource-tile">
                <span className="icon-box">
                  <Icon name="book" size={19} />
                </span>
                <span className="resource-body">
                  <strong>Base de conocimiento</strong>
                  <small>
                    {data.knowledge === null
                      ? "Cargando documentos…"
                      : totalDocs === 0
                        ? "Sin documentos cargados"
                        : `${readyDocs} de ${plural(totalDocs, "documento")} listos`}
                  </small>
                </span>
                <Icon name="chevronRight" size={16} className="resource-chevron" />
              </Link>

              <Link to="/equipo" className="resource-tile">
                <span className="icon-box">
                  <Icon name="team" size={19} />
                </span>
                <span className="resource-body">
                  <strong>Equipo de atención</strong>
                  <small>
                    {data.members === null ? "Cargando equipo…" : plural(data.members.length, "persona")}
                  </small>
                </span>
                <Icon name="chevronRight" size={16} className="resource-chevron" />
              </Link>

              <Link to="/cuenta/horario" className="resource-tile">
                <span className="icon-box">
                  <Icon name="clock" size={19} />
                </span>
                <span className="resource-body">
                  <strong>Horario de atención</strong>
                  <small>
                    {data.hours === null
                      ? "Cargando horario…"
                      : data.hours.open_now
                        ? `Abierto · ${data.hours.timezone}`
                        : `Fuera de horario · ${data.hours.timezone}`}
                  </small>
                </span>
                <Icon name="chevronRight" size={16} className="resource-chevron" />
              </Link>

              <Link to="/cuenta/instagram" className="resource-tile">
                <span className="icon-box">
                  <Icon name="instagram" size={19} />
                </span>
                <span className="resource-body">
                  <strong>Instagram Direct</strong>
                  <small>
                    {firstIg
                      ? firstIg.status === "open"
                        ? `${firstIg.username ? `@${firstIg.username}` : "Cuenta"} conectada`
                        : "Requiere reconexión"
                      : "Gestiona la conexión con tu cuenta"}
                  </small>
                </span>
                <Icon name="chevronRight" size={16} className="resource-chevron" />
              </Link>
            </div>
          </section>
        </div>

        <div className="home-col-side">
          <section className="card">
            <div className="card-head">
              <h2>Estado del agente</h2>
              {data.agent && <StatusPill tone="ice">v{data.agent.version}</StatusPill>}
            </div>
            {data.agent === null ? (
              <span className="skeleton" style={{ width: "100%", height: 48 }} aria-label="Cargando" />
            ) : (
              <div className="agent-summary">
                <div className="number-row">
                  <span className="icon-box icon-box-violet">
                    <Icon name="bot" size={20} />
                  </span>
                  <span>
                    <strong>{data.agent.name || "Agente Saint"}</strong>
                    <small>
                      {data.agent.updated_at ? `Actualizado ${timeAgo(data.agent.updated_at)}` : "Configuración activa"}
                    </small>
                  </span>
                </div>
                <dl className="kv-list">
                  <div>
                    <dt>Canales activos</dt>
                    <dd>{channelSummary}</dd>
                  </div>
                  <div>
                    <dt>Disponibilidad</dt>
                    <dd>
                      {data.hours === null ? (
                        "—"
                      ) : (
                        <StatusPill tone={data.hours.open_now ? "success" : "warn"} dot>
                          {data.hours.open_now ? "Abierto" : "Fuera de horario"}
                        </StatusPill>
                      )}
                    </dd>
                  </div>
                </dl>
              </div>
            )}
            <div className="card-foot-link">
              <Link to="/agente/personalidad">
                Configurar personalidad
                <Icon name="chevronRight" size={15} />
              </Link>
            </div>
          </section>

          <section className="card">
            <div className="card-head">
              <h2>{data.numbers && data.numbers.length > 1 ? "Tus números" : "Tu número"}</h2>
              {status && (
                <StatusPill tone={status.tone} dot>
                  {status.label}
                </StatusPill>
              )}
            </div>
            {data.numbers === null ? (
              <span className="skeleton" style={{ width: "100%", height: 44 }} aria-label="Cargando" />
            ) : number && status ? (
              <>
                <div className="number-row">
                  <span className="icon-box">
                    <Icon name="phone" size={20} />
                  </span>
                  <span>
                    <strong>{number.phone ? phone(number.phone) : "Número sin vincular"}</strong>
                    <small>
                      {data.numbers.length > 1 ? `y ${data.numbers.length - 1} más` : "Tu número de WhatsApp"}
                    </small>
                  </span>
                </div>
                <p className="muted">
                  Si el teléfono se desconecta, aquí te avisamos al momento y te mostramos cómo volver a conectarlo.
                </p>
              </>
            ) : (
              <p className="muted">
                Todavía no conectas un número. Conéctalo con un QR para que tu agente empiece a responder.
              </p>
            )}
            <div className="card-foot-link">
              <Link to="/numeros">
                {number ? "Ver números" : "Conectar un número"}
                <Icon name="chevronRight" size={15} />
              </Link>
            </div>
          </section>
        </div>
      </div>
    </main>
  );
}
