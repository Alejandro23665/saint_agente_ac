import { FormEvent, useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { ApiError } from "../api/client";
import {
  CANCEL_REASON_LABELS,
  FollowupChannel,
  FollowupCounts,
  FollowupJob,
  FollowupRule,
  FollowupRuleInput,
  FollowupStatus,
  FollowupTriggerType,
  STATUS_LABELS,
  TRIGGER_LABELS,
  followupsApi,
} from "../api/followups";
import { SalesPipeline, pipelinesApi } from "../api/pipelines";
import { useRole } from "../auth/session";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { ContextSplit, SalesContextPanel } from "../components/SalesContextPanel";
import { Modal } from "../components/Modal";
import { useToast } from "../components/Toast";
import { dateTime } from "../lib/format";
import "./followups.css";

function formatDelay(minutes: number): string {
  if (minutes < 60) return `${minutes} min`;
  if (minutes % 1440 === 0) {
    const days = minutes / 1440;
    return days === 1 ? "1 día" : `${days} días`;
  }
  const hours = Math.round((minutes / 60) * 10) / 10;
  return hours === 1 ? "1 hora" : `${hours} horas`;
}

function defaultForm(): FollowupRuleInput {
  return {
    name: "",
    description: "",
    is_active: true,
    trigger_type: "conversation_no_reply",
    pipeline_id: null,
    stage_id: null,
    channels: [],
    delay_minutes: 1440,
    respect_business_hours: true,
    schedule_window_start: "",
    schedule_window_end: "",
    message_template: "Hola {nombre}, ¿sigues interesado en continuar con tu consulta?",
    requires_review: true,
    max_per_target: 1,
    cooldown_hours: 24,
    max_attempts: 3,
  };
}

export function Followups() {
  const { canEdit } = useRole();
  const toast = useToast();

  const [tab, setTab] = useState<"jobs" | "rules">("jobs");
  const [counts, setCounts] = useState<FollowupCounts | null>(null);
  const [rules, setRules] = useState<FollowupRule[]>([]);
  const [jobs, setJobs] = useState<FollowupJob[]>([]);
  const [pipelines, setPipelines] = useState<SalesPipeline[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [query, setQuery] = useSearchParams();
  const rawFilter = query.get("estado") ?? "";
  const statusFilter = Object.prototype.hasOwnProperty.call(STATUS_LABELS, rawFilter) ? rawFilter as FollowupStatus : "";
  const setStatusFilter = (value: string) => setQuery(value ? { estado: value } : {});
  const [ruleFilter, setRuleFilter] = useState("");
  const [channelFilter, setChannelFilter] = useState<FollowupChannel | "">("");

  const [ruleModalOpen, setRuleModalOpen] = useState(false);
  const [editingRule, setEditingRule] = useState<FollowupRule | null>(null);
  const [form, setForm] = useState<FollowupRuleInput>(defaultForm());
  const [savingRule, setSavingRule] = useState(false);

  const [reviewJob, setReviewJob] = useState<FollowupJob | null>(null);
  const [reviewMessage, setReviewMessage] = useState("");
  const [submittingJob, setSubmittingJob] = useState(false);

  const [confirmPauseAll, setConfirmPauseAll] = useState(false);
  const [deletingRule, setDeletingRule] = useState<FollowupRule | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [c, r, j, p] = await Promise.all([
        followupsApi.counts(),
        followupsApi.listRules(),
        followupsApi.listJobs({
          status: statusFilter,
          rule_id: ruleFilter || undefined,
          channel: channelFilter,
        }),
        pipelinesApi.list(false).catch(() => [] as SalesPipeline[]),
      ]);
      setCounts(c);
      setRules(r);
      setJobs(j);
      setPipelines(p);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "No pudimos cargar los seguimientos");
    } finally {
      setLoading(false);
    }
  }, [statusFilter, ruleFilter, channelFilter]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  function openNewRule() {
    setEditingRule(null);
    setForm(defaultForm());
    setRuleModalOpen(true);
  }

  function openEditRule(rule: FollowupRule) {
    setEditingRule(rule);
    setForm({
      name: rule.name,
      description: rule.description ?? "",
      is_active: rule.is_active,
      trigger_type: rule.trigger_type,
      pipeline_id: rule.pipeline_id,
      stage_id: rule.stage_id,
      channels: rule.channels,
      delay_minutes: rule.delay_minutes,
      respect_business_hours: rule.respect_business_hours,
      schedule_window_start: rule.schedule_window_start ?? "",
      schedule_window_end: rule.schedule_window_end ?? "",
      message_template: rule.message_template,
      requires_review: rule.requires_review,
      max_per_target: rule.max_per_target,
      cooldown_hours: rule.cooldown_hours,
      max_attempts: rule.max_attempts,
    });
    setRuleModalOpen(true);
  }

  async function handleSaveRule(e: FormEvent) {
    e.preventDefault();
    setSavingRule(true);
    try {
      const payload: FollowupRuleInput = {
        ...form,
        description: form.description?.trim() || null,
        schedule_window_start: form.schedule_window_start?.trim() || null,
        schedule_window_end: form.schedule_window_end?.trim() || null,
        pipeline_id: form.trigger_type === "opportunity_inactive" ? form.pipeline_id || null : null,
        stage_id: form.trigger_type === "opportunity_inactive" ? form.stage_id || null : null,
      };
      if (editingRule) {
        await followupsApi.updateRule(editingRule.id, payload);
        toast.show("Regla de seguimiento actualizada");
      } else {
        await followupsApi.createRule(payload);
        toast.show("Regla de seguimiento creada");
      }
      setRuleModalOpen(false);
      await loadAll();
    } catch (err) {
      toast.show(err instanceof ApiError ? err.message : "No pudimos guardar la regla");
    } finally {
      setSavingRule(false);
    }
  }

  async function toggleRule(rule: FollowupRule) {
    try {
      await followupsApi.updateRule(rule.id, { is_active: !rule.is_active });
      toast.show(rule.is_active ? "Regla pausada" : "Regla activada");
      await loadAll();
    } catch (err) {
      toast.show(err instanceof ApiError ? err.message : "No pudimos cambiar el estado");
    }
  }

  async function confirmDeleteRule() {
    if (!deletingRule) return;
    try {
      await followupsApi.deleteRule(deletingRule.id);
      toast.show("Regla eliminada");
      setDeletingRule(null);
      await loadAll();
    } catch (err) {
      toast.show(err instanceof ApiError ? err.message : "No pudimos eliminar la regla");
    }
  }

  async function handlePauseAll() {
    try {
      const res = await followupsApi.pauseAll();
      toast.show(
        `Pausadas ${res.rules_paused} reglas y cancelados ${res.jobs_cancelled} seguimientos`,
      );
      setConfirmPauseAll(false);
      await loadAll();
    } catch (err) {
      toast.show(err instanceof ApiError ? err.message : "No pudimos pausar los seguimientos");
    }
  }

  async function handleApproveJob(e: FormEvent) {
    e.preventDefault();
    if (!reviewJob) return;
    setSubmittingJob(true);
    try {
      await followupsApi.approveJob(reviewJob.id, { message: reviewMessage.trim() });
      toast.show("Seguimiento aprobado y programado");
      setReviewJob(null);
      await loadAll();
    } catch (err) {
      toast.show(err instanceof ApiError ? err.message : "No pudimos aprobar el seguimiento");
    } finally {
      setSubmittingJob(false);
    }
  }

  async function handleCancelJob(job: FollowupJob) {
    try {
      await followupsApi.cancelJob(job.id, "cancelled_by_user");
      toast.show("Seguimiento cancelado");
      await loadAll();
    } catch (err) {
      toast.show(err instanceof ApiError ? err.message : "No pudimos cancelar el seguimiento");
    }
  }

  const selectedPipeline = pipelines.find((p) => p.id === form.pipeline_id) ?? null;

  return (
    <main className="fu-page">
      <header className="fu-header">
        <div>
          <h1>Seguimiento automático</h1>
          <p>
            Programa seguimientos controlados para conversaciones sin respuesta y oportunidades sin
            actividad, respetando bajas, horarios y límites por contacto.
          </p>
        </div>
        <div className="fu-header-actions">
          {canEdit && (
            <>
              <Button variant="secondary" onClick={() => setConfirmPauseAll(true)}>
                Pausar todos
              </Button>
              <Button onClick={openNewRule}>Nueva regla</Button>
            </>
          )}
        </div>
      </header>

      {error && (
        <Alert kind="error" title="No pudimos cargar los seguimientos">
          {error}
        </Alert>
      )}

      <ContextSplit context={reviewJob ? (
        <SalesContextPanel icon="chat" focusOnOpen title="Revisar seguimiento" onClose={() => setReviewJob(null)}>
          <form onSubmit={handleApproveJob} style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            <p style={{ margin: 0, color: "var(--muted)", fontSize: "0.9rem" }}>
              Cliente: <strong>{reviewJob.contact_name}</strong> · Regla:{" "}
              <strong>{reviewJob.rule_name}</strong>
            </p>
            <div className="fu-field">
              <label htmlFor="fu-review-msg">Texto a enviar</label>
              <textarea
                id="fu-review-msg"
                rows={4}
                required
                value={reviewMessage}
                onChange={(e) => setReviewMessage(e.target.value)}
              />
            </div>
            <div className="fu-actions" style={{ justifyContent: "flex-end" }}>
              <Button type="button" variant="secondary" onClick={() => setReviewJob(null)}>
                Cerrar
              </Button>
              <Button type="submit" disabled={submittingJob}>
                {submittingJob ? "Aprobando..." : "Aprobar y programar"}
              </Button>
            </div>
          </form>
        </SalesContextPanel>
      ) : (
        <SalesContextPanel title="Cola de mensajes" icon="clock">
          <p>Abre un seguimiento pendiente para revisar el mensaje antes de programarlo.</p>
          {counts && <dl className="sales-context-facts">
            <div><dt>Por revisar</dt><dd>{counts.pending_review}</dd></div>
            <div><dt>Programados</dt><dd>{counts.scheduled}</dd></div>
          </dl>}
        </SalesContextPanel>
      )}>
      {counts && (
        <section className="fu-kpis" aria-label="Resumen de seguimientos">
          <div className="fu-kpi">
            <span>Por revisar</span>
            <strong>{counts.pending_review}</strong>
          </div>
          <div className="fu-kpi">
            <span>Programados</span>
            <strong>{counts.scheduled}</strong>
          </div>
          <div className="fu-kpi">
            <span>Enviados</span>
            <strong>{counts.sent}</strong>
          </div>
          <div className="fu-kpi">
            <span>Cancelados</span>
            <strong>{counts.cancelled}</strong>
          </div>
          <div className="fu-kpi">
            <span>Fallidos</span>
            <strong>{counts.failed}</strong>
          </div>
          <div className="fu-kpi">
            <span>Reglas activas</span>
            <strong>
              {counts.active_rules}/{counts.total_rules}
            </strong>
          </div>
        </section>
      )}

      <div className="fu-tabs" role="tablist">
        <button
          role="tab"
          aria-selected={tab === "jobs"}
          className={`fu-tab ${tab === "jobs" ? "active" : ""}`}
          onClick={() => setTab("jobs")}
        >
          Seguimientos ({jobs.length})
        </button>
        <button
          role="tab"
          aria-selected={tab === "rules"}
          className={`fu-tab ${tab === "rules" ? "active" : ""}`}
          onClick={() => setTab("rules")}
        >
          Reglas ({rules.length})
        </button>
      </div>

      {tab === "jobs" ? (
        <>
          <div className="fu-filters">
            <select
              aria-label="Filtrar por estado"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as FollowupStatus | "")}
            >
              <option value="">Todos los estados</option>
              <option value="pending_review">Por revisar</option>
              <option value="scheduled">Programados</option>
              <option value="sent">Enviados</option>
              <option value="cancelled">Cancelados</option>
              <option value="failed">Fallidos</option>
            </select>

            <select
              aria-label="Filtrar por regla"
              value={ruleFilter}
              onChange={(e) => setRuleFilter(e.target.value)}
            >
              <option value="">Todas las reglas</option>
              {rules.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.name}
                </option>
              ))}
            </select>

            <select
              aria-label="Filtrar por canal"
              value={channelFilter}
              onChange={(e) => setChannelFilter(e.target.value as FollowupChannel | "")}
            >
              <option value="">Todos los canales</option>
              <option value="whatsapp">WhatsApp</option>
              <option value="instagram">Instagram</option>
            </select>
          </div>

          {loading ? (
            <div className="fu-empty">Cargando seguimientos...</div>
          ) : jobs.length === 0 ? (
            <div className="fu-empty">
              No hay seguimientos para los filtros seleccionados.
            </div>
          ) : (
            <div className="fu-list">
              {jobs.map((job) => (
                <article key={job.id} className="fu-card">
                  <div className="fu-card-top">
                    <div className="fu-card-title">
                      <strong>{job.contact_name}</strong>
                      <span className={`fu-pill fu-pill--${job.status}`}>
                        {STATUS_LABELS[job.status]}
                      </span>
                      <span className="fu-pill">
                        {job.channel === "whatsapp" ? "WhatsApp" : "Instagram"}
                      </span>
                      <span className="fu-pill">{job.rule_name}</span>
                    </div>
                    {(job.status === "pending_review" || job.status === "scheduled") && (
                      <div className="fu-actions">
                        <Button
                          variant="secondary"
                          onClick={() => {
                            setReviewJob(job);
                            setReviewMessage(job.rendered_body);
                          }}
                        >
                          {job.status === "pending_review" ? "Revisar y aprobar" : "Editar"}
                        </Button>
                        <Button variant="ghost" onClick={() => void handleCancelJob(job)}>
                          Cancelar
                        </Button>
                      </div>
                    )}
                  </div>

                  <div className="fu-body">{job.rendered_body}</div>

                  <div className="fu-meta">
                    <span>{TRIGGER_LABELS[job.trigger_type]}</span>
                    <span>
                      {job.sent_at
                        ? `Enviado: ${dateTime(job.sent_at)}`
                        : `Programado: ${dateTime(job.scheduled_for)}`}
                    </span>
                    <span>
                      Intentos: {job.attempts}/{job.max_attempts}
                    </span>
                    <Link to={`/clientes/${job.contact_id}`}>Ver cliente</Link>
                    {job.conversation_id && (
                      <Link to={`/bandeja/${job.conversation_id}`}>Abrir chat</Link>
                    )}
                    {job.opportunity_id && (
                      <Link to="/embudos">
                        Oportunidad: {job.opportunity_title || "Ver embudo"}
                      </Link>
                    )}
                  </div>

                  {job.cancel_reason && (
                    <div className="fu-meta">
                      <strong>Motivo de cancelación:</strong>{" "}
                      {CANCEL_REASON_LABELS[job.cancel_reason] ?? job.cancel_reason}
                    </div>
                  )}
                  {job.last_error && (
                    <Alert kind="error" title="Último error">
                      {job.last_error}
                    </Alert>
                  )}
                </article>
              ))}
            </div>
          )}
        </>
      ) : loading ? (
        <div className="fu-empty">Cargando reglas...</div>
      ) : rules.length === 0 ? (
        <div className="fu-empty">
          Aún no tienes reglas de seguimiento.{" "}
          {canEdit ? "Crea la primera para automatizar seguimientos controlados." : ""}
        </div>
      ) : (
        <div className="fu-list">
          {rules.map((rule) => (
            <article key={rule.id} className="fu-card">
              <div className="fu-card-top">
                <div className="fu-card-title">
                  <strong>{rule.name}</strong>
                  <span
                    className={`fu-pill ${rule.is_active ? "fu-pill--sent" : "fu-pill--cancelled"}`}
                  >
                    {rule.is_active ? "Activa" : "Pausada"}
                  </span>
                  <span className="fu-pill">{TRIGGER_LABELS[rule.trigger_type]}</span>
                  {rule.requires_review && (
                    <span className="fu-pill fu-pill--pending_review">Revisión previa</span>
                  )}
                </div>
                {canEdit && (
                  <div className="fu-actions">
                    <Button variant="secondary" onClick={() => void toggleRule(rule)}>
                      {rule.is_active ? "Pausar" : "Activar"}
                    </Button>
                    <Button variant="secondary" onClick={() => openEditRule(rule)}>
                      Editar
                    </Button>
                    <Button variant="ghost" onClick={() => setDeletingRule(rule)}>
                      Eliminar
                    </Button>
                  </div>
                )}
              </div>

              {rule.description && <p style={{ margin: 0, color: "var(--muted)" }}>{rule.description}</p>}

              <div className="fu-body">{rule.message_template}</div>

              <div className="fu-meta">
                <span>Espera: {formatDelay(rule.delay_minutes)}</span>
                <span>
                  Límite: máx. {rule.max_per_target} por caso · espera {rule.cooldown_hours} h entre
                  seguimientos al mismo contacto
                </span>
                <span>
                  Horario:{" "}
                  {rule.respect_business_hours ? "Horario del negocio" : "Sin horario comercial"}
                  {rule.schedule_window_start && rule.schedule_window_end
                    ? ` (${rule.schedule_window_start}–${rule.schedule_window_end})`
                    : ""}
                </span>
                {rule.pipeline_name && (
                  <span>
                    Embudo: {rule.pipeline_name}
                    {rule.stage_name ? ` · ${rule.stage_name}` : ""}
                  </span>
                )}
                <span>Pendientes: {rule.pending_count}</span>
                <span>Enviados: {rule.sent_count}</span>
              </div>
            </article>
          ))}
        </div>
      )}

      </ContextSplit>
      {ruleModalOpen && (
        <Modal
          title={editingRule ? "Editar regla de seguimiento" : "Nueva regla de seguimiento"}
          onClose={() => setRuleModalOpen(false)}
        >
          <form onSubmit={handleSaveRule} style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            <div className="fu-field">
              <label htmlFor="fu-name">Nombre de la regla</label>
              <input
                id="fu-name"
                required
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                placeholder="Ej. Recordatorio 24 h sin respuesta"
              />
            </div>

            <div className="fu-form-grid">
              <div className="fu-field">
                <label htmlFor="fu-trigger">Disparador</label>
                <select
                  id="fu-trigger"
                  value={form.trigger_type}
                  onChange={(e) =>
                    setForm({
                      ...form,
                      trigger_type: e.target.value as FollowupTriggerType,
                      pipeline_id: null,
                      stage_id: null,
                    })
                  }
                >
                  <option value="conversation_no_reply">Conversación sin respuesta</option>
                  <option value="opportunity_inactive">Oportunidad sin actividad</option>
                </select>
              </div>

              <div className="fu-field">
                <label htmlFor="fu-delay">Espera (minutos)</label>
                <input
                  id="fu-delay"
                  type="number"
                  min={15}
                  max={43200}
                  required
                  value={form.delay_minutes}
                  onChange={(e) => setForm({ ...form, delay_minutes: Number(e.target.value) })}
                />
              </div>
            </div>

            {form.trigger_type === "opportunity_inactive" && (
              <div className="fu-form-grid">
                <div className="fu-field">
                  <label htmlFor="fu-pipeline">Embudo (opcional)</label>
                  <select
                    id="fu-pipeline"
                    value={form.pipeline_id ?? ""}
                    onChange={(e) =>
                      setForm({ ...form, pipeline_id: e.target.value || null, stage_id: null })
                    }
                  >
                    <option value="">Cualquier embudo</option>
                    {pipelines.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="fu-field">
                  <label htmlFor="fu-stage">Etapa (opcional)</label>
                  <select
                    id="fu-stage"
                    value={form.stage_id ?? ""}
                    disabled={!selectedPipeline}
                    onChange={(e) => setForm({ ...form, stage_id: e.target.value || null })}
                  >
                    <option value="">Cualquier etapa</option>
                    {selectedPipeline?.stages.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.name}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            )}

            <div className="fu-form-grid">
              <div className="fu-field">
                <label htmlFor="fu-win-start">Ventana desde (HH:MM, opcional)</label>
                <input
                  id="fu-win-start"
                  placeholder="09:00"
                  value={form.schedule_window_start ?? ""}
                  onChange={(e) => setForm({ ...form, schedule_window_start: e.target.value })}
                />
              </div>
              <div className="fu-field">
                <label htmlFor="fu-win-end">Ventana hasta (HH:MM, opcional)</label>
                <input
                  id="fu-win-end"
                  placeholder="18:00"
                  value={form.schedule_window_end ?? ""}
                  onChange={(e) => setForm({ ...form, schedule_window_end: e.target.value })}
                />
              </div>
            </div>

            <div className="fu-form-grid">
              <div className="fu-field">
                <label htmlFor="fu-max-target">Máximo por caso (1-3)</label>
                <input
                  id="fu-max-target"
                  type="number"
                  min={1}
                  max={3}
                  value={form.max_per_target ?? 1}
                  onChange={(e) => setForm({ ...form, max_per_target: Number(e.target.value) })}
                />
              </div>
              <div className="fu-field">
                <label htmlFor="fu-cooldown">Espera entre envíos al contacto (h)</label>
                <input
                  id="fu-cooldown"
                  type="number"
                  min={1}
                  max={720}
                  value={form.cooldown_hours ?? 24}
                  onChange={(e) => setForm({ ...form, cooldown_hours: Number(e.target.value) })}
                />
              </div>
            </div>

            <div className="fu-field">
              <label htmlFor="fu-template">Mensaje de seguimiento</label>
              <textarea
                id="fu-template"
                rows={3}
                required
                value={form.message_template}
                onChange={(e) => setForm({ ...form, message_template: e.target.value })}
              />
              <small style={{ color: "var(--muted)" }}>
                Variables disponibles: {"{nombre}"}, {"{empresa}"}, {"{oportunidad}"}, {"{etapa}"}
              </small>
            </div>

            <label className="fu-check">
              <input
                type="checkbox"
                checked={form.respect_business_hours ?? true}
                onChange={(e) => setForm({ ...form, respect_business_hours: e.target.checked })}
              />
              Respetar horario de atención del negocio
            </label>

            <label className="fu-check">
              <input
                type="checkbox"
                checked={form.requires_review ?? true}
                onChange={(e) => setForm({ ...form, requires_review: e.target.checked })}
              />
              Requerir revisión humana antes de enviar (recomendado)
            </label>

            <div className="fu-notice">
              Saint cancela automáticamente el seguimiento si el cliente responde, pide no ser
              contactado, un asesor toma el caso o la oportunidad cambia de estado.
            </div>

            <div className="fu-actions" style={{ justifyContent: "flex-end" }}>
              <Button type="button" variant="secondary" onClick={() => setRuleModalOpen(false)}>
                Cancelar
              </Button>
              <Button type="submit" disabled={savingRule}>
                {savingRule ? "Guardando..." : "Guardar regla"}
              </Button>
            </div>
          </form>
        </Modal>
      )}



      {confirmPauseAll && (
        <ConfirmDialog
          title="Pausar todos los seguimientos"
          confirmLabel="Sí, pausar todos"
          danger
          onConfirm={() => void handlePauseAll()}
          onClose={() => setConfirmPauseAll(false)}
        >
          Se pausarán todas las reglas activas y se cancelarán los seguimientos pendientes o
          programados. Podrás reactivar cada regla cuando quieras.
        </ConfirmDialog>
      )}

      {deletingRule && (
        <ConfirmDialog
          title={`Eliminar regla "${deletingRule.name}"`}
          confirmLabel="Eliminar regla"
          danger
          onConfirm={() => void confirmDeleteRule()}
          onClose={() => setDeletingRule(null)}
        >
          Se cancelarán los seguimientos pendientes de esta regla y se eliminará de forma
          permanente.
        </ConfirmDialog>
      )}
    </main>
  );
}
