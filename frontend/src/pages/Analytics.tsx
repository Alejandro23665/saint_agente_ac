import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";

import {
  analyticsApi,
  type ChannelFilter,
  type CommercialAnalyticsReport,
  type CurrencyAmount,
  type DataStatus,
} from "../api/analytics";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { EmptyState, StatusPill } from "../components/Feedback";
import { errorText } from "../lib/useResource";
import "./analytics.css";

const CHANNEL_LABELS: Record<string, string> = {
  whatsapp: "WhatsApp",
  instagram: "Instagram",
  manual: "Manual",
  agent: "Agente IA",
  rule: "Regla automática",
};

const ORDER_STATUS_LABELS: Record<string, string> = {
  pending: "Pendiente",
  confirmed: "Confirmado",
  in_progress: "En proceso",
  ready: "Listo",
  delivered: "Entregado",
  cancelled: "Cancelado",
};

function isoDaysAgo(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() - days);
  return d.toISOString().slice(0, 10);
}

function formatMoneyList(items: CurrencyAmount[]): string {
  if (!items.length) return "Sin montos";
  return items
    .map(
      (item) =>
        `${item.currency} ${item.amount.toLocaleString("es", {
          minimumFractionDigits: 2,
          maximumFractionDigits: 2,
        })}`
    )
    .join(" · ");
}

function formatDuration(seconds: number | null): string {
  if (seconds === null) return "Sin datos";
  if (seconds < 60) return `${Math.round(seconds)} s`;
  if (seconds < 3600) return `${(seconds / 60).toFixed(1)} min`;
  return `${(seconds / 3600).toFixed(1)} h`;
}

function formatHours(hours: number | null): string {
  if (hours === null) return "Sin datos";
  if (hours < 1) return `${Math.round(hours * 60)} min`;
  if (hours < 48) return `${hours.toFixed(1)} h`;
  return `${(hours / 24).toFixed(1)} d`;
}

function statusBadge(status: DataStatus) {
  if (status === "complete") return <StatusPill tone="success">Completa</StatusPill>;
  if (status === "partial") return <StatusPill tone="warn">Parcial</StatusPill>;
  return <StatusPill tone="muted">Sin datos</StatusPill>;
}

type DimensionTab = "channel" | "owner" | "agent";
type SeriesMetric = "opportunities_created" | "conversations" | "appointments" | "quotes_created";

export function Analytics() {
  const [dateFrom, setDateFrom] = useState(() => isoDaysAgo(29));
  const [dateTo, setDateTo] = useState(() => isoDaysAgo(0));
  const [pipelineId, setPipelineId] = useState("");
  const [channel, setChannel] = useState<ChannelFilter | "">("");
  const [ownerUserId, setOwnerUserId] = useState("");
  const [agentId, setAgentId] = useState("");

  const [report, setReport] = useState<CommercialAnalyticsReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [dimensionTab, setDimensionTab] = useState<DimensionTab>("channel");
  const [seriesMetric, setSeriesMetric] = useState<SeriesMetric>("opportunities_created");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await analyticsApi.commercial({
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
        pipeline_id: pipelineId || undefined,
        channel: channel || undefined,
        owner_user_id: ownerUserId || undefined,
        agent_id: agentId || undefined,
      });
      setReport(data);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setLoading(false);
    }
  }, [dateFrom, dateTo, pipelineId, channel, ownerUserId, agentId]);

  useEffect(() => {
    void load();
  }, [load]);

  const applyPreset = (days: number) => {
    setDateFrom(isoDaysAgo(days - 1));
    setDateTo(isoDaysAgo(0));
  };

  const resetFilters = () => {
    setDateFrom(isoDaysAgo(29));
    setDateTo(isoDaysAgo(0));
    setPipelineId("");
    setChannel("");
    setOwnerUserId("");
    setAgentId("");
  };

  const dailyMax = useMemo(() => {
    if (!report) return 1;
    const maxVal = Math.max(
      ...report.breakdowns.daily_series.map((d) => d[seriesMetric]),
      0
    );
    return maxVal > 0 ? maxVal : 1;
  }, [report, seriesMetric]);

  return (
    <div className="analytics-page">
      <header className="analytics-card-head">
        <div>
          <h1 style={{ margin: 0 }}>Analíticas comerciales</h1>
          <p className="analytics-card-note">
            Métricas rastreables de tu embudo, tiempos de respuesta, seguimiento, agenda, cotizaciones y campañas.
          </p>
        </div>
        <Button variant="secondary" onClick={() => void load()} disabled={loading}>
          {loading ? "Actualizando..." : "Actualizar"}
        </Button>
      </header>

      <section className="analytics-filters" aria-label="Filtros de analíticas">
        <div className="analytics-filter-field">
          <label htmlFor="an-from">Desde</label>
          <input
            id="an-from"
            type="date"
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
          />
        </div>
        <div className="analytics-filter-field">
          <label htmlFor="an-to">Hasta</label>
          <input
            id="an-to"
            type="date"
            value={dateTo}
            onChange={(e) => setDateTo(e.target.value)}
          />
        </div>
        <div className="analytics-filter-field">
          <label htmlFor="an-pipeline">Embudo</label>
          <select
            id="an-pipeline"
            value={pipelineId}
            onChange={(e) => setPipelineId(e.target.value)}
          >
            <option value="">Todos / Principal</option>
            {report?.filters_meta.pipelines.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </select>
        </div>
        <div className="analytics-filter-field">
          <label htmlFor="an-channel">Canal / Origen</label>
          <select
            id="an-channel"
            value={channel}
            onChange={(e) => setChannel(e.target.value as ChannelFilter | "")}
          >
            <option value="">Todos</option>
            {(report?.filters_meta.channels ?? []).map((c) => (
              <option key={c.id} value={c.id}>
                {c.label}
              </option>
            ))}
          </select>
        </div>
        <div className="analytics-filter-field">
          <label htmlFor="an-owner">Responsable</label>
          <select
            id="an-owner"
            value={ownerUserId}
            onChange={(e) => setOwnerUserId(e.target.value)}
          >
            <option value="">Todos</option>
            {report?.filters_meta.owners.map((o) => (
              <option key={o.id} value={o.id}>
                {o.label}
              </option>
            ))}
          </select>
        </div>
        <div className="analytics-filter-field">
          <label htmlFor="an-agent">Agente IA</label>
          <select
            id="an-agent"
            value={agentId}
            onChange={(e) => setAgentId(e.target.value)}
          >
            <option value="">Todos</option>
            {report?.filters_meta.agents.map((a) => (
              <option key={a.id} value={a.id}>
                {a.label}
              </option>
            ))}
          </select>
        </div>

        <div className="analytics-presets">
          <Button variant="ghost" small onClick={() => applyPreset(7)}>
            7 días
          </Button>
          <Button variant="ghost" small onClick={() => applyPreset(30)}>
            30 días
          </Button>
          <Button variant="ghost" small onClick={() => applyPreset(90)}>
            90 días
          </Button>
          <Button variant="secondary" small onClick={resetFilters}>
            Limpiar
          </Button>
        </div>
      </section>

      {error && (
        <Alert kind="error" title="No pudimos cargar las analíticas">
          {error}
        </Alert>
      )}

      {report && (
        <>
          <div className="analytics-meta-bar">
            <span>
              Periodo: <strong>{report.filters.date_from}</strong> a{" "}
              <strong>{report.filters.date_to}</strong> · Zona horaria:{" "}
              <strong>{report.timezone}</strong>
            </span>
            <span>
              Datos calculados directamente desde los registros de Saint (sin estimar ingresos reales).
            </span>
          </div>

          <section className="analytics-kpi-grid" aria-label="Resumen de oportunidades y respuesta">
            <article className="analytics-kpi">
              <div className="analytics-kpi-head">
                <span>Oportunidades creadas</span>
                {statusBadge(report.opportunities.data_status)}
              </div>
              <div className="analytics-kpi-value">
                {report.opportunities.created_in_period}
              </div>
              <div className="analytics-kpi-sub">
                Abiertas actuales: {report.opportunities.open_total_current} · Ganadas:{" "}
                {report.opportunities.won_in_period} · Perdidas: {report.opportunities.lost_in_period}
              </div>
            </article>

            <article className="analytics-kpi">
              <div className="analytics-kpi-head">
                <span>Valor estimado abierto</span>
                <StatusPill tone="muted">Estimado</StatusPill>
              </div>
              <div className="analytics-kpi-value">
                {formatMoneyList(report.opportunities.estimated_open_value_by_currency)}
              </div>
              <div className="analytics-kpi-sub">
                {report.opportunities.opportunities_without_value > 0
                  ? `${report.opportunities.opportunities_without_value} oportunidad(es) sin monto estimado.`
                  : "Todas las oportunidades del periodo tienen monto estimado."}
              </div>
            </article>

            <article className="analytics-kpi">
              <div className="analytics-kpi-head">
                <span>Valor estimado ganado</span>
                <StatusPill tone="muted">Estimado</StatusPill>
              </div>
              <div className="analytics-kpi-value">
                {formatMoneyList(report.opportunities.estimated_won_value_by_currency)}
              </div>
              <div className="analytics-kpi-sub">
                Tasa de cierre:{" "}
                {report.opportunities.win_rate_pct !== null
                  ? `${report.opportunities.win_rate_pct}%`
                  : "Sin cierres en el periodo"}
              </div>
            </article>

            <article className="analytics-kpi">
              <div className="analytics-kpi-head">
                <span>Primera respuesta</span>
                {statusBadge(report.response_time.data_status)}
              </div>
              <div className="analytics-kpi-value">
                {formatDuration(report.response_time.avg_first_response_seconds)}
              </div>
              <div className="analytics-kpi-sub">
                Mediana: {formatDuration(report.response_time.median_first_response_seconds)} · Bot:{" "}
                {formatDuration(report.response_time.avg_bot_response_seconds)} · Asesor:{" "}
                {formatDuration(report.response_time.avg_human_response_seconds)}
              </div>
            </article>
          </section>

          <div className="analytics-disclaimer">{report.opportunities.disclaimer}</div>

          {report.weekly_audit && (
            <section className="analytics-card" aria-label="Auditor comercial inteligente">
              <div className="analytics-card-head">
                <div>
                  <h2>Auditor comercial inteligente</h2>
                  <p className="analytics-card-note">
                    Hallazgos detectados automáticamente a partir de tus conversaciones, intenciones y cierres reales del periodo.
                  </p>
                </div>
                <StatusPill tone="ice">Basado en datos reales</StatusPill>
              </div>

              <div className="analytics-stat-row">
                <div className="analytics-stat-pill">
                  <span>Sentimiento negativo</span>
                  <strong>{report.weekly_audit.negative_sentiment_count}</strong>
                </div>
                <div className="analytics-stat-pill">
                  <span>Derivadas a humano</span>
                  <strong>{report.weekly_audit.handoff_requested_count}</strong>
                </div>
                <div className="analytics-stat-pill">
                  <span>Preguntas pendientes</span>
                  <strong>{report.weekly_audit.unanswered_questions.length}</strong>
                </div>
              </div>

              {report.weekly_audit.top_intents.length > 0 && (
                <p className="analytics-card-note">
                  <strong>Intenciones más frecuentes:</strong>{" "}
                  {report.weekly_audit.top_intents.map((i) => `${i.label} (${i.count})`).join(" · ")}
                </p>
              )}

              {report.weekly_audit.top_loss_reasons.length > 0 && (
                <p className="analytics-card-note">
                  <strong>Motivos de oportunidades perdidas:</strong>{" "}
                  {report.weekly_audit.top_loss_reasons.map((r) => `${r.label} (${r.count})`).join(" · ")}
                </p>
              )}

              {report.weekly_audit.unanswered_questions.length > 0 && (
                <div className="analytics-disclaimer">
                  <strong>Preguntas sin respuesta detectadas:</strong>{" "}
                  {report.weekly_audit.unanswered_questions.join(" | ")}
                </div>
              )}

              <div className="analytics-grid-2">
                {report.weekly_audit.recommendations.map((rec) => (
                  <article key={rec.title} className="analytics-stat-pill" style={{ gap: "0.45rem" }}>
                    <strong>{rec.title}</strong>
                    <span>{rec.detail}</span>
                    <div style={{ marginTop: "0.2rem" }}>
                      <Link to={rec.target_path} className="btn btn-secondary btn-small">
                        {rec.action_label}
                      </Link>
                    </div>
                  </article>
                ))}
              </div>
            </section>
          )}

          <section className="analytics-card">
            <div className="analytics-card-head">
              <div>
                <h2>
                  Conversión y tiempo por etapa
                  {report.funnel.pipeline_name ? ` · ${report.funnel.pipeline_name}` : ""}
                </h2>
                <p className="analytics-card-note">{report.funnel.note}</p>
              </div>
              {statusBadge(report.funnel.data_status)}
            </div>

            {report.funnel.stages.length === 0 ? (
              <EmptyState icon="chart" title="Sin etapas disponibles">
                Crea un embudo de ventas para medir la conversión y el tiempo medio por etapa.
              </EmptyState>
            ) : (
              <div className="analytics-table-wrap">
                <table className="analytics-table">
                  <thead>
                    <tr>
                      <th>Etapa</th>
                      <th>Abiertas actuales</th>
                      <th>Alcanzaron la etapa</th>
                      <th>Conversión vs anterior</th>
                      <th>Tiempo medio en etapa</th>
                    </tr>
                  </thead>
                  <tbody>
                    {report.funnel.stages.map((st) => (
                      <tr key={st.stage_id}>
                        <td>
                          <strong>{st.stage_name}</strong>
                        </td>
                        <td>{st.current_open_count}</td>
                        <td>{st.entered_count}</td>
                        <td>
                          {st.conversion_from_previous_pct !== null
                            ? `${st.conversion_from_previous_pct}%`
                            : "—"}
                        </td>
                        <td>
                          {formatHours(st.avg_hours_in_stage)}
                          {st.duration_samples > 0 ? ` (${st.duration_samples} trans.)` : ""}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="analytics-card">
            <div className="analytics-card-head">
              <div>
                <h2>Evolución diaria ({report.timezone})</h2>
                <p className="analytics-card-note">
                  Actividad diaria sin duplicados para los días del rango seleccionado.
                </p>
              </div>
              <div className="analytics-tabs">
                {(
                  [
                    ["opportunities_created", "Oportunidades"],
                    ["conversations", "Conversaciones"],
                    ["appointments", "Citas"],
                    ["quotes_created", "Cotizaciones"],
                  ] as const
                ).map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    className={`analytics-tab ${seriesMetric === key ? "is-active" : ""}`}
                    onClick={() => setSeriesMetric(key)}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            <div className="analytics-daily-chart" role="img" aria-label="Serie diaria de actividad">
              {report.breakdowns.daily_series.map((pt) => {
                const value = pt[seriesMetric];
                const pct = Math.max(4, Math.round((value / dailyMax) * 100));
                return (
                  <div
                    key={pt.day}
                    className="analytics-daily-col"
                    title={`${pt.day}: ${value}`}
                  >
                    <div className="analytics-daily-bar" style={{ height: `${pct}%` }} />
                    <span className="analytics-daily-label">{pt.day.slice(5)}</span>
                  </div>
                );
              })}
            </div>
          </section>

          <div className="analytics-grid-2">
            <section className="analytics-card">
              <div className="analytics-card-head">
                <div>
                  <h2>Seguimiento automático</h2>
                  <p className="analytics-card-note">{report.followups.note}</p>
                </div>
                {statusBadge(report.followups.data_status)}
              </div>
              <div className="analytics-stat-row">
                <div className="analytics-stat-pill">
                  <span>Total periodo</span>
                  <strong>{report.followups.total_in_period}</strong>
                </div>
                <div className="analytics-stat-pill">
                  <span>Enviados</span>
                  <strong>{report.followups.sent}</strong>
                </div>
                <div className="analytics-stat-pill">
                  <span>Programados</span>
                  <strong>{report.followups.scheduled}</strong>
                </div>
                <div className="analytics-stat-pill">
                  <span>En revisión</span>
                  <strong>{report.followups.pending_review}</strong>
                </div>
                <div className="analytics-stat-pill">
                  <span>Cancelados</span>
                  <strong>{report.followups.cancelled}</strong>
                </div>
                <div className="analytics-stat-pill">
                  <span>Fallidos</span>
                  <strong>{report.followups.failed}</strong>
                </div>
              </div>
            </section>

            <section className="analytics-card">
              <div className="analytics-card-head">
                <div>
                  <h2>Agenda y citas</h2>
                  <p className="analytics-card-note">{report.appointments.note}</p>
                </div>
                {statusBadge(report.appointments.data_status)}
              </div>
              <div className="analytics-stat-row">
                <div className="analytics-stat-pill">
                  <span>Total citas</span>
                  <strong>{report.appointments.total_in_period}</strong>
                </div>
                <div className="analytics-stat-pill">
                  <span>Confirmadas</span>
                  <strong>{report.appointments.confirmed}</strong>
                </div>
                <div className="analytics-stat-pill">
                  <span>Completadas</span>
                  <strong>{report.appointments.completed}</strong>
                </div>
                <div className="analytics-stat-pill">
                  <span>Canceladas</span>
                  <strong>{report.appointments.cancelled}</strong>
                </div>
                <div className="analytics-stat-pill">
                  <span>No asistió</span>
                  <strong>{report.appointments.no_show}</strong>
                </div>
                <div className="analytics-stat-pill">
                  <span>Por IA / Panel</span>
                  <strong>
                    {report.appointments.by_source.ai ?? 0} / {report.appointments.by_source.panel ?? 0}
                  </strong>
                </div>
              </div>
            </section>

            <section className="analytics-card">
              <div className="analytics-card-head">
                <div>
                  <h2>Cotizaciones y pedidos</h2>
                  <p className="analytics-card-note">
                    Cotizaciones creadas en el periodo y pedidos operativos derivados.
                  </p>
                </div>
                {statusBadge(report.quotes_and_orders.data_status)}
              </div>
              <div className="analytics-stat-row">
                <div className="analytics-stat-pill">
                  <span>Cotizaciones</span>
                  <strong>{report.quotes_and_orders.quotes_created}</strong>
                </div>
                <div className="analytics-stat-pill">
                  <span>Enviadas</span>
                  <strong>{report.quotes_and_orders.quotes_sent}</strong>
                </div>
                <div className="analytics-stat-pill">
                  <span>Aceptadas</span>
                  <strong>{report.quotes_and_orders.quotes_accepted}</strong>
                </div>
                <div className="analytics-stat-pill">
                  <span>Tasa aceptación</span>
                  <strong>
                    {report.quotes_and_orders.acceptance_rate_pct !== null
                      ? `${report.quotes_and_orders.acceptance_rate_pct}%`
                      : "Sin datos"}
                  </strong>
                </div>
                <div className="analytics-stat-pill">
                  <span>Pedidos</span>
                  <strong>{report.quotes_and_orders.orders_created}</strong>
                </div>
              </div>
              <p className="analytics-card-note">
                Cotizado (estimado):{" "}
                <strong>{formatMoneyList(report.quotes_and_orders.quoted_amount_by_currency)}</strong>{" "}
                · Aceptado (estimado):{" "}
                <strong>{formatMoneyList(report.quotes_and_orders.accepted_amount_by_currency)}</strong>
              </p>
              <p className="analytics-card-note">
                Pedidos por estado:{" "}
                {Object.entries(report.quotes_and_orders.orders_by_status)
                  .map(([k, v]) => `${ORDER_STATUS_LABELS[k] ?? k}: ${v}`)
                  .join(" · ")}
              </p>
              <div className="analytics-disclaimer">{report.quotes_and_orders.disclaimer}</div>
            </section>

            <section className="analytics-card">
              <div className="analytics-card-head">
                <div>
                  <h2>Campañas de WhatsApp</h2>
                  <p className="analytics-card-note">{report.campaigns.note}</p>
                </div>
                {statusBadge(report.campaigns.data_status)}
              </div>
              <div className="analytics-stat-row">
                <div className="analytics-stat-pill">
                  <span>Campañas</span>
                  <strong>{report.campaigns.campaigns_in_period}</strong>
                </div>
                <div className="analytics-stat-pill">
                  <span>Aceptado API</span>
                  <strong>{report.campaigns.accepted}</strong>
                </div>
                <div className="analytics-stat-pill">
                  <span>Entregados</span>
                  <strong>{report.campaigns.delivered}</strong>
                </div>
                <div className="analytics-stat-pill">
                  <span>Leídos</span>
                  <strong>{report.campaigns.read}</strong>
                </div>
                <div className="analytics-stat-pill">
                  <span>Respondidos</span>
                  <strong>{report.campaigns.replied}</strong>
                </div>
                <div className="analytics-stat-pill">
                  <span>Fallidos</span>
                  <strong>{report.campaigns.failed}</strong>
                </div>
              </div>
              <div className="analytics-disclaimer">{report.campaigns.attribution_note}</div>
            </section>
          </div>

          <section className="analytics-card">
            <div className="analytics-card-head">
              <div>
                <h2>Rendimiento por dimensión</h2>
                <p className="analytics-card-note">
                  Desglose por canal, responsable comercial y agente IA dentro del periodo filtrado.
                </p>
              </div>
              <div className="analytics-tabs">
                <button
                  type="button"
                  className={`analytics-tab ${dimensionTab === "channel" ? "is-active" : ""}`}
                  onClick={() => setDimensionTab("channel")}
                >
                  Por canal
                </button>
                <button
                  type="button"
                  className={`analytics-tab ${dimensionTab === "owner" ? "is-active" : ""}`}
                  onClick={() => setDimensionTab("owner")}
                >
                  Por responsable
                </button>
                <button
                  type="button"
                  className={`analytics-tab ${dimensionTab === "agent" ? "is-active" : ""}`}
                  onClick={() => setDimensionTab("agent")}
                >
                  Por agente IA
                </button>
              </div>
            </div>

            {dimensionTab === "channel" && (
              report.breakdowns.by_channel.length === 0 ? (
                <EmptyState icon="chart" title="Sin actividad por canal">
                  No hay registros en este periodo.
                </EmptyState>
              ) : (
                <div className="analytics-table-wrap">
                  <table className="analytics-table">
                    <thead>
                      <tr>
                        <th>Canal / Origen</th>
                        <th>Conversaciones</th>
                        <th>Primera respuesta</th>
                        <th>Oportunidades creadas</th>
                        <th>Ganadas</th>
                        <th>Seguimientos enviados</th>
                      </tr>
                    </thead>
                    <tbody>
                      {report.breakdowns.by_channel.map((row) => (
                        <tr key={row.channel}>
                          <td>
                            <strong>{CHANNEL_LABELS[row.channel] ?? row.channel}</strong>
                          </td>
                          <td>{row.conversations}</td>
                          <td>{formatDuration(row.avg_first_response_seconds)}</td>
                          <td>{row.opportunities_created}</td>
                          <td>{row.opportunities_won}</td>
                          <td>{row.followups_sent}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )
            )}

            {dimensionTab === "owner" && (
              report.breakdowns.by_owner.length === 0 ? (
                <EmptyState icon="team" title="Sin actividad por responsable">
                  Asigna responsables en clientes, conversaciones u oportunidades.
                </EmptyState>
              ) : (
                <div className="analytics-table-wrap">
                  <table className="analytics-table">
                    <thead>
                      <tr>
                        <th>Responsable</th>
                        <th>Oportunidades abiertas</th>
                        <th>Ganadas</th>
                        <th>Perdidas</th>
                        <th>Valor estimado ganado</th>
                        <th>Conversaciones asignadas</th>
                      </tr>
                    </thead>
                    <tbody>
                      {report.breakdowns.by_owner.map((row) => (
                        <tr key={row.user_id}>
                          <td>
                            <strong>{row.name}</strong>
                          </td>
                          <td>{row.opportunities_open}</td>
                          <td>{row.opportunities_won}</td>
                          <td>{row.opportunities_lost}</td>
                          <td>{formatMoneyList(row.estimated_won_by_currency)}</td>
                          <td>{row.conversations_assigned}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )
            )}

            {dimensionTab === "agent" && (
              report.breakdowns.by_agent.length === 0 ? (
                <EmptyState icon="bot" title="Sin actividad por agente IA">
                  No hay conversaciones atendidas por agentes en este periodo.
                </EmptyState>
              ) : (
                <div className="analytics-table-wrap">
                  <table className="analytics-table">
                    <thead>
                      <tr>
                        <th>Agente IA</th>
                        <th>Conversaciones</th>
                        <th>Transferidas a humano</th>
                        <th>Primera respuesta promedio</th>
                      </tr>
                    </thead>
                    <tbody>
                      {report.breakdowns.by_agent.map((row) => (
                        <tr key={row.agent_id}>
                          <td>
                            <strong>{row.name}</strong>
                          </td>
                          <td>{row.conversations}</td>
                          <td>{row.handoffs_to_human}</td>
                          <td>{formatDuration(row.avg_first_response_seconds)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )
            )}
          </section>

          <section className="analytics-card">
            <div className="analytics-card-head">
              <div>
                <h2>Definición y trazabilidad de métricas</h2>
                <p className="analytics-card-note">
                  Fuente exacta en Saint, criterio de periodo y disponibilidad de cada bloque.
                </p>
              </div>
            </div>
            <div className="analytics-table-wrap">
              <table className="analytics-table">
                <thead>
                  <tr>
                    <th>Métrica</th>
                    <th>Fuente</th>
                    <th>Base de periodo</th>
                    <th>Estado</th>
                    <th>Alcance</th>
                  </tr>
                </thead>
                <tbody>
                  {report.definitions.map((def) => (
                    <tr key={def.key}>
                      <td>
                        <strong>{def.label}</strong>
                      </td>
                      <td>
                        <code>{def.source}</code>
                      </td>
                      <td>{def.period_basis}</td>
                      <td>{statusBadge(def.status)}</td>
                      <td>{def.note}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </div>
  );
}
