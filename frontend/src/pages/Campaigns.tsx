import { FormEvent, useCallback, useEffect, useRef, useState } from "react";

import {
  AudiencePreview,
  CAMPAIGN_STATUS_LABELS,
  CampaignRecipient,
  CampaignStatus,
  RECIPIENT_STATUS_LABELS,
  TEMPLATE_STATUS_LABELS,
  TemplateCategory,
  WhatsAppCampaign,
  WhatsAppTemplate,
  campaignsApi,
} from "../api/campaigns";
import { ApiError } from "../api/client";
import { useRole } from "../auth/session";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { ContextSplit, SalesContextPanel } from "../components/SalesContextPanel";
import { Modal } from "../components/Modal";
import { useToast } from "../components/Toast";
import { useDashboard } from "../layout/dashboard";
import { dateTime } from "../lib/format";
import "./campaigns.css";

export function Campaigns() {
  const { canEdit } = useRole();
  const { numbers } = useDashboard();
  const toast = useToast();

  const [tab, setTab] = useState<"campaigns" | "templates">("campaigns");
  const [statusFilter, setStatusFilter] = useState<CampaignStatus | "">("");
  const [campaigns, setCampaigns] = useState<WhatsAppCampaign[]>([]);
  const [templates, setTemplates] = useState<WhatsAppTemplate[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Modal de plantilla
  const [tplModal, setTplModal] = useState(false);
  const [tplName, setTplName] = useState("");
  const [tplLang, setTplLang] = useState("es");
  const [tplCat, setTplCat] = useState<TemplateCategory>("marketing");
  const [tplBody, setTplBody] = useState("Hola {{1}}, tenemos una novedad para ti.");
  const [savingTpl, setSavingTpl] = useState(false);

  // Modal de campaña
  const [campModal, setCampModal] = useState(false);
  const [campName, setCampName] = useState("");
  const [campDesc, setCampDesc] = useState("");
  const [campTplId, setCampTplId] = useState("");
  const [campChannelId, setCampChannelId] = useState("");
  const [campStatusFilter, setCampStatusFilter] = useState<"" | "lead" | "customer">("");
  const [campRate, setCampRate] = useState(30);
  const [campCooldown, setCampCooldown] = useState(72);
  const [preview, setPreview] = useState<AudiencePreview | null>(null);
  const [loadingPreview, setLoadingPreview] = useState(false);
  const [savingCamp, setSavingCamp] = useState(false);

  // Destinatarios y confirmaciones
  const [viewingCamp, setViewingCamp] = useState<WhatsAppCampaign | null>(null);
  const [recipients, setRecipients] = useState<CampaignRecipient[]>([]);
  const [recipientsLoading, setRecipientsLoading] = useState(false);
  const [recipientsError, setRecipientsError] = useState(false);
  const recipientsRequest = useRef(0);
  const [cancellingCamp, setCancellingCamp] = useState<WhatsAppCampaign | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [c, t] = await Promise.all([
        campaignsApi.listCampaigns(statusFilter),
        campaignsApi.listTemplates(),
      ]);
      setCampaigns(c);
      setTemplates(t);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "No pudimos cargar las campañas");
    } finally {
      setLoading(false);
    }
  }, [statusFilter]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const officialWaNumbers = (numbers ?? []).filter(
    (n) => (n as { provider?: string }).provider === "meta_cloud",
  );

  async function handleCreateTemplate(e: FormEvent) {
    e.preventDefault();
    setSavingTpl(true);
    try {
      await campaignsApi.createTemplate({
        name: tplName.trim(),
        language: tplLang.trim(),
        category: tplCat,
        body_text: tplBody.trim(),
      });
      toast.show("Plantilla registrada (pendiente de confirmación de Meta)");
      setTplModal(false);
      setTplName("");
      await loadAll();
    } catch (err) {
      toast.show(err instanceof ApiError ? err.message : "No pudimos guardar la plantilla");
    } finally {
      setSavingTpl(false);
    }
  }

  async function handleSyncTemplates() {
    try {
      await campaignsApi.syncTemplates();
      toast.show("Sincronización verificada");
      await loadAll();
    } catch (err) {
      toast.show(err instanceof ApiError ? err.message : "No pudimos sincronizar con Meta");
    }
  }

  async function handlePreviewAudience() {
    setLoadingPreview(true);
    try {
      const res = await campaignsApi.previewAudience({
        filters: {
          sales_statuses: campStatusFilter ? [campStatusFilter] : [],
        },
        contact_cooldown_hours: campCooldown,
      });
      setPreview(res);
    } catch (err) {
      toast.show(err instanceof ApiError ? err.message : "No pudimos calcular la audiencia");
    } finally {
      setLoadingPreview(false);
    }
  }

  async function handleCreateCampaign(e: FormEvent) {
    e.preventDefault();
    if (!campTplId) {
      toast.show("Selecciona una plantilla");
      return;
    }
    setSavingCamp(true);
    try {
      await campaignsApi.createCampaign({
        name: campName.trim(),
        description: campDesc.trim() || null,
        template_id: campTplId,
        channel_instance_id: campChannelId || null,
        audience_filters: {
          sales_statuses: campStatusFilter ? [campStatusFilter] : [],
        },
        rate_limit_per_minute: campRate,
        contact_cooldown_hours: campCooldown,
      });
      toast.show("Borrador de campaña creado");
      setCampModal(false);
      setCampName("");
      setCampDesc("");
      setPreview(null);
      await loadAll();
    } catch (err) {
      toast.show(err instanceof ApiError ? err.message : "No pudimos crear la campaña");
    } finally {
      setSavingCamp(false);
    }
  }

  async function runCampaignAction(
    action: () => Promise<WhatsAppCampaign>,
    successMsg: string,
  ) {
    try {
      await action();
      toast.show(successMsg);
      await loadAll();
    } catch (err) {
      toast.show(err instanceof ApiError ? err.message : "No pudimos completar la acción");
    }
  }

  async function openRecipients(camp: WhatsAppCampaign) {
    const request = ++recipientsRequest.current;
    setViewingCamp(camp);
    setRecipients([]);
    setRecipientsError(false);
    setRecipientsLoading(true);
    try {
      const list = await campaignsApi.listRecipients(camp.id);
      if (request === recipientsRequest.current) setRecipients(list);
    } catch {
      if (request === recipientsRequest.current) setRecipientsError(true);
    } finally {
      if (request === recipientsRequest.current) setRecipientsLoading(false);
    }
  }

  return (
    <main className="cp-page">
      <header className="cp-header">
        <div>
          <h1>Campañas de WhatsApp</h1>
          <p>
            Construye borradores, revisa audiencias con consentimiento válido y controla resultados
            separados por estado real del canal.
          </p>
        </div>
        {canEdit && (
          <div className="cp-actions">
            <Button variant="secondary" onClick={() => void handleSyncTemplates()}>
              Sincronizar plantillas Meta
            </Button>
            <Button variant="secondary" onClick={() => setTplModal(true)}>
              Nueva plantilla
            </Button>
            <Button
              onClick={() => {
                setCampTplId(templates[0]?.id ?? "");
                setCampChannelId(officialWaNumbers[0]?.id ?? "");
                setPreview(null);
                setCampModal(true);
              }}
            >
              Nueva campaña
            </Button>
          </div>
        )}
      </header>

      {officialWaNumbers.length === 0 && (
        <Alert kind="info" title="WhatsApp API oficial requerida para envíos">
          Puedes construir borradores, gestionar plantillas y calcular audiencias aquí. El envío
          real solo se habilita al conectar una cuenta oficial de WhatsApp Cloud API (Módulo 03) con
          plantillas confirmadas como aprobadas por Meta.
        </Alert>
      )}

      {error && (
        <Alert kind="error" title="No pudimos cargar las campañas">
          {error}
        </Alert>
      )}

      <div className="cp-tabs" role="tablist">
        <button
          role="tab"
          aria-selected={tab === "campaigns"}
          className={`cp-tab ${tab === "campaigns" ? "active" : ""}`}
          onClick={() => setTab("campaigns")}
        >
          Campañas ({campaigns.length})
        </button>
        <button
          role="tab"
          aria-selected={tab === "templates"}
          className={`cp-tab ${tab === "templates" ? "active" : ""}`}
          onClick={() => setTab("templates")}
        >
          Plantillas ({templates.length})
        </button>
      </div>

      <ContextSplit context={viewingCamp ? (
        <SalesContextPanel key={viewingCamp.id} icon="team" focusOnOpen
          title={`Destinatarios · ${viewingCamp.name}`}
          onClose={() => { recipientsRequest.current++; setViewingCamp(null); }}
        >
          {recipientsLoading ? <p role="status">Cargando destinatarios…</p> : recipientsError ? (
            <Alert kind="error" title="No se pudo cargar la lista">
              <Button variant="secondary" small onClick={() => void openRecipients(viewingCamp)}>Reintentar</Button>
            </Alert>
          ) : recipients.length === 0 ? (
            <p style={{ color: "var(--muted)" }}>
              Esta campaña todavía no tiene destinatarios generados (se generan al programar).
            </p>
          ) : (
            <div className="table-wrap"><table className="cp-table">
              <thead>
                <tr>
                  <th>Contacto</th>
                  <th>Teléfono</th>
                  <th>Estado</th>
                </tr>
              </thead>
              <tbody>
                {recipients.map((r) => (
                  <tr key={r.id}>
                    <td>{r.contact_name}</td>
                    <td>{r.phone_e164}</td>
                    <td>{RECIPIENT_STATUS_LABELS[r.status]}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
          )}
        </SalesContextPanel>
      ) : (
        <SalesContextPanel title="Canal de envío" icon="phone">
          <p>{officialWaNumbers.length ? `${officialWaNumbers.length} cuentas oficiales de WhatsApp disponibles.` : "Conecta una cuenta oficial de WhatsApp para programar campañas."}</p>
        </SalesContextPanel>
      )}>
      {tab === "campaigns" ? (
        <>
          <div>
            <select
              aria-label="Filtrar campañas por estado"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as CampaignStatus | "")}
              style={{
                padding: "7px 12px",
                borderRadius: 8,
                border: "1px solid var(--border)",
                background: "var(--surface)",
                color: "var(--text)",
              }}
            >
              <option value="">Todos los estados</option>
              <option value="draft">Borrador</option>
              <option value="scheduled">Programada</option>
              <option value="running">En curso</option>
              <option value="paused">Pausada</option>
              <option value="completed">Completada</option>
              <option value="cancelled">Cancelada</option>
            </select>
          </div>

          {loading ? (
            <div className="cp-empty">Cargando campañas...</div>
          ) : campaigns.length === 0 ? (
            <div className="cp-empty">
              Aún no hay campañas registradas. Crea un borrador para calcular tu audiencia sin
              enviar mensajes.
            </div>
          ) : (
            <div className="cp-list">
              {campaigns.map((camp) => (
                <article key={camp.id} className="cp-card">
                  <div className="cp-card-top">
                    <div className="cp-title">
                      <strong>{camp.name}</strong>
                      <span className={`cp-pill cp-pill--${camp.status}`}>
                        {CAMPAIGN_STATUS_LABELS[camp.status]}
                      </span>
                      <span className={`cp-pill cp-pill--${camp.template_meta_status}`}>
                        Plantilla: {camp.template_name} (
                        {TEMPLATE_STATUS_LABELS[camp.template_meta_status]})
                      </span>
                    </div>
                    <div className="cp-actions">
                      <Button variant="ghost" onClick={() => void openRecipients(camp)}>
                        Destinatarios
                      </Button>
                      {canEdit && camp.status === "draft" && !camp.approved_at && (
                        <Button
                          variant="secondary"
                          onClick={() =>
                            void runCampaignAction(
                              () => campaignsApi.approveCampaign(camp.id),
                              "Campaña aprobada",
                            )
                          }
                        >
                          Aprobar
                        </Button>
                      )}
                      {canEdit && (camp.status === "draft" || camp.status === "paused") && (
                        <Button
                          onClick={() =>
                            void runCampaignAction(
                              () => campaignsApi.scheduleCampaign(camp.id),
                              "Campaña programada",
                            )
                          }
                        >
                          Programar
                        </Button>
                      )}
                      {canEdit && (camp.status === "scheduled" || camp.status === "running") && (
                        <Button
                          variant="secondary"
                          onClick={() =>
                            void runCampaignAction(
                              () => campaignsApi.pauseCampaign(camp.id),
                              "Campaña pausada",
                            )
                          }
                        >
                          Pausar
                        </Button>
                      )}
                      {canEdit && camp.status !== "completed" && camp.status !== "cancelled" && (
                        <Button variant="ghost" onClick={() => setCancellingCamp(camp)}>
                          Cancelar
                        </Button>
                      )}
                    </div>
                  </div>

                  {camp.description && (
                    <p style={{ margin: 0, color: "var(--muted)" }}>{camp.description}</p>
                  )}

                  <div className="cp-metrics">
                    <div className="cp-metric">
                      <span>Audiencia elegible</span>
                      <strong>{camp.audience_snapshot?.eligible ?? camp.metrics.total}</strong>
                    </div>
                    <div className="cp-metric">
                      <span>Aceptados (API)</span>
                      <strong>{camp.metrics.accepted}</strong>
                    </div>
                    <div className="cp-metric">
                      <span>Entregados</span>
                      <strong>{camp.metrics.delivered}</strong>
                    </div>
                    <div className="cp-metric">
                      <span>Leídos</span>
                      <strong>{camp.metrics.read}</strong>
                    </div>
                    <div className="cp-metric">
                      <span>Respuestas</span>
                      <strong>{camp.metrics.replied}</strong>
                    </div>
                    <div className="cp-metric">
                      <span>Errores</span>
                      <strong>{camp.metrics.failed}</strong>
                    </div>
                  </div>

                  <div className="cp-meta">
                    <span>Velocidad máx.: {camp.rate_limit_per_minute}/min</span>
                    <span>Enfriamiento por contacto: {camp.contact_cooldown_hours} h</span>
                    {camp.approved_at && <span>Aprobada: {dateTime(camp.approved_at)}</span>}
                    {camp.scheduled_for && <span>Programada: {dateTime(camp.scheduled_for)}</span>}
                    {camp.audience_snapshot?.excluded_no_consent ? (
                      <span>
                        Excluidos sin consentimiento: {camp.audience_snapshot.excluded_no_consent}
                      </span>
                    ) : null}
                    {camp.audience_snapshot?.excluded_opted_out ? (
                      <span>Excluidos por baja: {camp.audience_snapshot.excluded_opted_out}</span>
                    ) : null}
                  </div>
                </article>
              ))}
            </div>
          )}
        </>
      ) : loading ? (
        <div className="cp-empty">Cargando plantillas...</div>
      ) : templates.length === 0 ? (
        <div className="cp-empty">
          No hay plantillas registradas todavía. Crea una plantilla o sincroniza desde Meta.
        </div>
      ) : (
        <div className="cp-list">
          {templates.map((tpl) => (
            <article key={tpl.id} className="cp-card">
              <div className="cp-card-top">
                <div className="cp-title">
                  <strong>{tpl.name}</strong>
                  <span className={`cp-pill cp-pill--${tpl.meta_status}`}>
                    {TEMPLATE_STATUS_LABELS[tpl.meta_status]}
                  </span>
                  <span className="cp-pill">{tpl.category}</span>
                  <span className="cp-pill">{tpl.language}</span>
                </div>
                {canEdit && (
                  <Button
                    variant="ghost"
                    onClick={() =>
                      void (async () => {
                        try {
                          await campaignsApi.deleteTemplate(tpl.id);
                          toast.show("Plantilla eliminada");
                          await loadAll();
                        } catch (err) {
                          toast.show(
                            err instanceof ApiError ? err.message : "No pudimos eliminarla",
                          );
                        }
                      })()
                    }
                  >
                    Eliminar
                  </Button>
                )}
              </div>
              <div className="cp-body">{tpl.body_text}</div>
              <div className="cp-meta">
                <span>Variables: {tpl.variables.length ? tpl.variables.join(", ") : "Ninguna"}</span>
                {tpl.last_synced_at && (
                  <span>Sincronizada con Meta: {dateTime(tpl.last_synced_at)}</span>
                )}
                {tpl.meta_rejection_reason && <span>Motivo: {tpl.meta_rejection_reason}</span>}
              </div>
            </article>
          ))}
        </div>
      )}

      </ContextSplit>
      {tplModal && (
        <Modal title="Nueva plantilla de WhatsApp" onClose={() => setTplModal(false)}>
          <form
            onSubmit={handleCreateTemplate}
            style={{ display: "flex", flexDirection: "column", gap: 12 }}
          >
            <div className="cp-field">
              <label htmlFor="tpl-name">Nombre técnico (minúsculas y _)</label>
              <input
                id="tpl-name"
                required
                value={tplName}
                onChange={(e) => setTplName(e.target.value)}
                placeholder="promo_clientes_vip"
              />
            </div>
            <div className="cp-grid">
              <div className="cp-field">
                <label htmlFor="tpl-lang">Idioma</label>
                <input
                  id="tpl-lang"
                  required
                  value={tplLang}
                  onChange={(e) => setTplLang(e.target.value)}
                  placeholder="es"
                />
              </div>
              <div className="cp-field">
                <label htmlFor="tpl-cat">Categoría</label>
                <select
                  id="tpl-cat"
                  value={tplCat}
                  onChange={(e) => setTplCat(e.target.value as TemplateCategory)}
                >
                  <option value="marketing">Marketing</option>
                  <option value="utility">Utilidad</option>
                  <option value="authentication">Autenticación</option>
                </select>
              </div>
            </div>
            <div className="cp-field">
              <label htmlFor="tpl-body">Cuerpo del mensaje</label>
              <textarea
                id="tpl-body"
                rows={4}
                required
                value={tplBody}
                onChange={(e) => setTplBody(e.target.value)}
              />
              <small style={{ color: "var(--muted)" }}>
                Usa variables numeradas como {"{{1}}"}, {"{{2}}"}. Saint nunca aprueba plantillas
                localmente: solo Meta confirma su aprobación.
              </small>
            </div>
            <div className="cp-actions" style={{ justifyContent: "flex-end" }}>
              <Button type="button" variant="secondary" onClick={() => setTplModal(false)}>
                Cancelar
              </Button>
              <Button type="submit" disabled={savingTpl}>
                {savingTpl ? "Guardando..." : "Guardar plantilla"}
              </Button>
            </div>
          </form>
        </Modal>
      )}

      {campModal && (
        <Modal title="Nuevo borrador de campaña" onClose={() => setCampModal(false)}>
          <form
            onSubmit={handleCreateCampaign}
            style={{ display: "flex", flexDirection: "column", gap: 12 }}
          >
            <div className="cp-field">
              <label htmlFor="camp-name">Nombre de la campaña</label>
              <input
                id="camp-name"
                required
                value={campName}
                onChange={(e) => setCampName(e.target.value)}
                placeholder="Lanzamiento temporada"
              />
            </div>
            <div className="cp-field">
              <label htmlFor="camp-desc">Descripción (opcional)</label>
              <input
                id="camp-desc"
                value={campDesc}
                onChange={(e) => setCampDesc(e.target.value)}
              />
            </div>
            <div className="cp-grid">
              <div className="cp-field">
                <label htmlFor="camp-tpl">Plantilla</label>
                <select
                  id="camp-tpl"
                  required
                  value={campTplId}
                  onChange={(e) => setCampTplId(e.target.value)}
                >
                  <option value="">Selecciona una plantilla</option>
                  {templates.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.name} ({TEMPLATE_STATUS_LABELS[t.meta_status]})
                    </option>
                  ))}
                </select>
              </div>
              <div className="cp-field">
                <label htmlFor="camp-status">Estado comercial (audiencia)</label>
                <select
                  id="camp-status"
                  value={campStatusFilter}
                  onChange={(e) =>
                    setCampStatusFilter(e.target.value as "" | "lead" | "customer")
                  }
                >
                  <option value="">Todos con consentimiento</option>
                  <option value="lead">Solo prospectos (leads)</option>
                  <option value="customer">Solo clientes</option>
                </select>
              </div>
            </div>
            <div className="cp-grid">
              <div className="cp-field">
                <label htmlFor="camp-rate">Límite por minuto</label>
                <input
                  id="camp-rate"
                  type="number"
                  min={1}
                  max={600}
                  value={campRate}
                  onChange={(e) => setCampRate(Number(e.target.value))}
                />
              </div>
              <div className="cp-field">
                <label htmlFor="camp-cool">Enfriamiento por contacto (h)</label>
                <input
                  id="camp-cool"
                  type="number"
                  min={1}
                  max={720}
                  value={campCooldown}
                  onChange={(e) => setCampCooldown(Number(e.target.value))}
                />
              </div>
            </div>

            <div className="cp-audience-box">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <strong>Vista previa de audiencia (solo consentimiento válido)</strong>
                <Button
                  type="button"
                  variant="secondary"
                  disabled={loadingPreview}
                  onClick={() => void handlePreviewAudience()}
                >
                  {loadingPreview ? "Calculando..." : "Calcular audiencia"}
                </Button>
              </div>
              {preview && (
                <div>
                  <div>
                    <strong>Elegibles: {preview.eligible}</strong>
                  </div>
                  <div style={{ color: "var(--muted)" }}>
                    Excluidos — sin consentimiento: {preview.excluded_no_consent} · bajas:{" "}
                    {preview.excluded_opted_out} · bloqueados: {preview.excluded_blocked} ·
                    duplicados: {preview.excluded_duplicate} · enfriamiento:{" "}
                    {preview.excluded_cooldown}
                  </div>
                </div>
              )}
            </div>

            <div className="cp-actions" style={{ justifyContent: "flex-end" }}>
              <Button type="button" variant="secondary" onClick={() => setCampModal(false)}>
                Cancelar
              </Button>
              <Button type="submit" disabled={savingCamp}>
                {savingCamp ? "Guardando..." : "Guardar borrador"}
              </Button>
            </div>
          </form>
        </Modal>
      )}



      {cancellingCamp && (
        <ConfirmDialog
          title={`Cancelar campaña "${cancellingCamp.name}"`}
          confirmLabel="Sí, cancelar campaña"
          danger
          onConfirm={() =>
            void runCampaignAction(
              () => campaignsApi.cancelCampaign(cancellingCamp.id),
              "Campaña cancelada",
            )
          }
          onClose={() => setCancellingCamp(null)}
        >
          Se detendrán todos los envíos pendientes de esta campaña. Los mensajes ya aceptados por el
          canal conservan su registro.
        </ConfirmDialog>
      )}
    </main>
  );
}
