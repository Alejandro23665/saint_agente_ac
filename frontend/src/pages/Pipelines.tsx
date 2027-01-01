import { useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";

import {
  OPPORTUNITY_ORIGIN_LABELS,
  OPPORTUNITY_STATUS_LABELS,
  pipelinesApi,
  STAGE_COLOR_LABELS,
} from "../api/pipelines";
import type {
  OpportunityDetail,
  SalesOpportunity,
  SalesPipeline,
  StageColor,
} from "../api/pipelines";
import { useRole } from "../auth/session";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { Icon } from "../components/Icon";
import { Spinner, StatusPill } from "../components/Feedback";
import { SelectField, TextField } from "../components/Field";
import { Modal } from "../components/Modal";
import { OpportunityCreateModal } from "../components/OpportunityModal";
import { SalesContextPanel } from "../components/SalesContextPanel";
import { useDashboard } from "../layout/dashboard";
import { dateTime } from "../lib/format";
import { errorText, useResource } from "../lib/useResource";
import "./pipelines.css";
import "./sales-workspace.css";

const EVENT_TYPE_LABELS: Record<string, string> = {
  created: "Oportunidad creada",
  stage_changed: "Cambio de etapa",
  status_changed: "Cambio de estado",
  owner_changed: "Cambio de responsable",
  updated: "Datos actualizados",
};

const EVENT_SOURCE_LABELS: Record<string, string> = {
  panel: "Panel",
  agent: "Agente IA",
  rule: "Regla automática",
  system: "Sistema",
};

const QUICK_TEMPLATES: { name: string; description: string; hint: string }[] = [
  {
    name: "Ventas por WhatsApp",
    description: "Seguimiento de clientes que preguntan por chats de WhatsApp e Instagram.",
    hint: "Ideal si recibes consultas diarias por chat y envías precios o cotizaciones.",
  },
  {
    name: "Cotizaciones y presupuestos",
    description: "Control de propuestas enviadas pendientes de aprobación.",
    hint: "Ideal si envías presupuestos y necesitas recordar a quién dar seguimiento.",
  },
];

function summarizeMoney(items: SalesOpportunity[]): string | null {
  const totals = new Map<string, number>();
  for (const item of items) {
    if (item.estimated_value == null || item.estimated_value === "") continue;
    const numeric = Number(item.estimated_value);
    if (!Number.isFinite(numeric)) continue;
    const code = (item.currency || "USD").toUpperCase();
    totals.set(code, (totals.get(code) ?? 0) + numeric);
  }
  if (totals.size === 0) return null;
  return Array.from(totals.entries())
    .map(([code, amount]) => `${code} ${amount.toLocaleString("es-ES", { minimumFractionDigits: 0, maximumFractionDigits: 2 })}`)
    .join(" · ");
}

export function Pipelines() {
  const { canEdit } = useRole();
  const { members } = useDashboard();
  const [selectedPipelineId, setSelectedPipelineId] = useState("");
  const [filters, setFilters] = useState({
    status: "open",
    owner_user_id: "",
    origin: "",
    q: "",
  });
  const [showFilters, setShowFilters] = useState(false);
  const [guideDismissed, setGuideDismissed] = useState(true);
  const [creatingPipeline, setCreatingPipeline] = useState(false);
  const [creatingTemplate, setCreatingTemplate] = useState<string | null>(null);
  const [creatingOpp, setCreatingOpp] = useState<string | null>(null);
  const [managingStages, setManagingStages] = useState(false);
  const [selection, setSelection] = useState<{ id: string; pipelineId: string } | null>(null);
  const [showEmptyGuide, setShowEmptyGuide] = useState(true);
  const selectionTrigger = useRef<HTMLButtonElement | null>(null);
  const [closingOpp, setClosingOpp] = useState<{ opp: SalesOpportunity; status: "won" | "lost" } | null>(null);
  const [closeReason, setCloseReason] = useState("");
  const [asList, setAsList] = useState(false);
  const [draggingOppId, setDraggingOppId] = useState<string | null>(null);
  const [dropStageId, setDropStageId] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const pipelines = useResource(() => pipelinesApi.list(false));
  const list = pipelines.data ?? [];
  const activePipeline = list.find((p) => p.id === selectedPipelineId) ?? list[0] ?? null;

  const opportunities = useResource(
    () =>
      activePipeline
        ? pipelinesApi.opportunities({
            pipeline_id: activePipeline.id,
            status: filters.status || undefined,
            owner_user_id: filters.owner_user_id || undefined,
            origin: filters.origin || undefined,
            q: filters.q.trim() || undefined,
          })
        : Promise.resolve([]),
    [activePipeline?.id, filters],
  );

  const visibleOpps = opportunities.data ?? [];
  const detailId = selection?.pipelineId === activePipeline?.id ? selection?.id : undefined;
  const detailRevision = visibleOpps.find((opp) => opp.id === detailId)?.updated_at;
  const showGuide = showEmptyGuide && !detailId && visibleOpps.length === 0;
  const totalValueLabel = useMemo(() => summarizeMoney(visibleOpps), [visibleOpps]);
  const extraFiltersCount =
    (filters.owner_user_id ? 1 : 0) + (filters.origin ? 1 : 0) + (filters.q.trim() ? 1 : 0);

  function closeDetail() {
    setSelection(null);
    selectionTrigger.current?.focus();
  }

  async function createFromTemplate(template: { name: string; description: string }) {
    setCreatingTemplate(template.name);
    setError(null);
    try {
      const created = await pipelinesApi.create({
        name: template.name,
        description: template.description,
      });
      setSelectedPipelineId(created.id);
      await pipelines.reload();
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setCreatingTemplate(null);
    }
  }

  async function moveStage(opp: SalesOpportunity, nextStageId: string) {
    if (opp.stage_id === nextStageId) return;
    setBusyId(opp.id);
    setError(null);
    try {
      await pipelinesApi.updateOpportunity(opp.id, { stage_id: nextStageId });
      await opportunities.reload();
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setBusyId(null);
    }
  }

  async function confirmClose() {
    if (!closingOpp) return;
    setBusyId(closingOpp.opp.id);
    setError(null);
    try {
      await pipelinesApi.updateOpportunity(closingOpp.opp.id, {
        status: closingOpp.status,
        close_reason: closeReason.trim() || null,
      });
      setClosingOpp(null);
      setCloseReason("");
      await opportunities.reload();
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setBusyId(null);
    }
  }

  async function archivePipeline(pipeline: SalesPipeline) {
    setBusyId(pipeline.id);
    setError(null);
    try {
      await pipelinesApi.update(pipeline.id, { is_archived: true });
      setSelectedPipelineId("");
      await pipelines.reload();
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setBusyId(null);
    }
  }

  function handleDropOnStage(stageId: string) {
    setDropStageId(null);
    if (!draggingOppId) return;
    const dragged = visibleOpps.find((o) => o.id === draggingOppId);
    setDraggingOppId(null);
    if (dragged && dragged.status === "open" && dragged.stage_id !== stageId) {
      void moveStage(dragged, stageId);
    }
  }

  return (
    <main className="page pipe-page sales-workspace">
      <header className="sales-heading pipe-head">
        <div className="sales-heading-title">
          <span className="sales-heading-icon"><Icon name="layers" size={23} /></span>
          <div>
            <h1>Embudos de ventas</h1>
            <p>{activePipeline ? activePipeline.name : "Organiza tus oportunidades por etapa."}</p>
          </div>
        </div>
        <div className="pipe-actions">
          {activePipeline && guideDismissed && (
            <Button variant="ghost" small onClick={() => setGuideDismissed(false)}>
              ¿Cómo funciona?
            </Button>
          )}
          {canEdit && (
            <Button variant="secondary" onClick={() => setCreatingPipeline(true)}>
              Nuevo embudo
            </Button>
          )}
          {canEdit && activePipeline && (
            <Button variant="secondary" onClick={() => setManagingStages(true)}>
              Etapas
            </Button>
          )}
          {activePipeline && (
            <Button icon="plus" onClick={() => setCreatingOpp("")}>
              Nueva oportunidad
            </Button>
          )}
        </div>
        {activePipeline && (
          <section className="pipe-summary" aria-label="Resumen del embudo">
            <div className="pipe-stat">
              <small className="muted">
                {filters.status === "open"
                  ? "Ventas en curso"
                  : filters.status === "won"
                    ? "Ventas ganadas"
                    : filters.status === "lost"
                      ? "Ventas perdidas"
                      : "Total mostradas"}
              </small>
              <strong>{visibleOpps.length}</strong>
            </div>
            <div className="pipe-stat">
              <small className="muted">Valor estimado</small>
              <strong>{totalValueLabel ?? "Sin monto"}</strong>
            </div>
          </section>
        )}
      </header>

      {error && <Alert kind="error" title="Error en embudos">{error}</Alert>}

      {activePipeline && !guideDismissed && (
        <section className="card pipe-explainer" aria-label="Cómo usar el embudo de ventas">
          <div className="pipe-explainer-head">
            <div>
              <strong>¿Para qué sirve esta pantalla?</strong>
              <p className="muted">
                En WhatsApp los chats se mezclan y se pierden las cotizaciones. Aquí separas solo a
                los clientes que quieren comprar para ver en qué paso va cada venta.
              </p>
            </div>
            <Button small variant="ghost" onClick={() => setGuideDismissed(true)}>
              Ocultar ayuda
            </Button>
          </div>
          <ol className="pipe-explainer-steps">
            <li>
              <span className="pipe-step-num">1</span>
              <div>
                <strong>Anota cada posible venta</strong>
                <small className="muted">
                  Crea una tarjeta aquí, desde un chat en <Link to="/bandeja">Conversaciones</Link> o
                  automáticamente con <Link to="/reglas">Reglas</Link>.
                </small>
              </div>
            </li>
            <li>
              <span className="pipe-step-num">2</span>
              <div>
                <strong>Muévela hacia la derecha</strong>
                <small className="muted">
                  Arrastra la tarjeta o pulsa <em>Avanzar</em> cuando respondas, envíes presupuesto o
                  negocies.
                </small>
              </div>
            </li>
            <li>
              <span className="pipe-step-num">3</span>
              <div>
                <strong>Cierra como Ganada o Perdida</strong>
                <small className="muted">
                  Así limpias tu tablero y sabes exactamente cuánto vendiste y por qué se perdieron
                  otras ventas.
                </small>
              </div>
            </li>
          </ol>
        </section>
      )}

      {activePipeline && (
        <section className="pipe-toolbar pipe-board-toolbar">
          <SelectField
            label="Embudo"
            value={activePipeline.id}
            onChange={(e) => setSelectedPipelineId(e.target.value)}
          >
            {list.map((p) => (
              <option key={p.id} value={p.id}>{p.name}</option>
            ))}
          </SelectField>
          <SelectField
            label="Estado"
            value={filters.status}
            onChange={(e) => setFilters((f) => ({ ...f, status: e.target.value }))}
          >
            <option value="">Todos</option>
            <option value="open">Abiertas</option>
            <option value="won">Ganadas</option>
            <option value="lost">Perdidas</option>
          </SelectField>
          <TextField
            label="Buscar"
            type="search"
            placeholder="Título, producto o cliente"
            value={filters.q}
            onChange={(e) => setFilters((f) => ({ ...f, q: e.target.value }))}
          />
          <Button
            small
            variant="secondary"
            onClick={() => setShowFilters((v) => !v)}
          >
            {showFilters
              ? "Menos filtros"
              : extraFiltersCount > 0
                ? `Más filtros (${extraFiltersCount})`
                : "Más filtros"}
          </Button>
          <div className="pipe-view-switch" role="group" aria-label="Vista de oportunidades">
            <Button small variant={asList ? "ghost" : "secondary"} aria-pressed={!asList} onClick={() => setAsList(false)}>Tablero</Button>
            <Button small variant={asList ? "secondary" : "ghost"} aria-pressed={asList} onClick={() => setAsList(true)}>Lista</Button>
          </div>
          {showFilters && (
            <>
              <SelectField
                label="Responsable"
                value={filters.owner_user_id}
                onChange={(e) => setFilters((f) => ({ ...f, owner_user_id: e.target.value }))}
              >
                <option value="">Todos</option>
                {(members ?? []).map((m) => (
                  <option key={m.user_id} value={m.user_id}>{m.full_name}</option>
                ))}
              </SelectField>
              <SelectField
                label="Origen"
                value={filters.origin}
                onChange={(e) => setFilters((f) => ({ ...f, origin: e.target.value }))}
              >
                <option value="">Todos</option>
                {Object.entries(OPPORTUNITY_ORIGIN_LABELS).map(([k, label]) => (
                  <option key={k} value={k}>{label}</option>
                ))}
              </SelectField>
              {canEdit && (
                <Button
                  small
                  variant="ghost"
                  busy={busyId === activePipeline.id}
                  onClick={() => void archivePipeline(activePipeline)}
                >
                  Archivar embudo
                </Button>
              )}
            </>
          )}
        </section>
      )}

      {pipelines.loading && <Spinner label="Cargando embudos" />}

      {!pipelines.loading && !activePipeline && (
        <section className="card pipe-onboarding">
          <div className="pipe-onboarding-intro">
            <h2>Organiza tus ventas paso a paso</h2>
            <p className="muted">
              Cuando un cliente pregunta por WhatsApp o Instagram, su mensaje se pierde entre otros
              chats. Un embudo ordena cada posible venta en columnas para que sepas a quién le
              enviaste precio, quién está decidiendo y cuánto dinero tienes por cerrar.
            </p>
          </div>

          <div className="pipe-flow-preview" aria-label="Ejemplo de etapas del embudo">
            <div className="pipe-flow-step">
              <span className="pipe-step-num">1</span>
              <strong>Nuevo prospecto</strong>
              <small className="muted">Acaba de preguntar</small>
            </div>
            <span className="pipe-flow-arrow" aria-hidden="true">→</span>
            <div className="pipe-flow-step">
              <span className="pipe-step-num">2</span>
              <strong>Contactado</strong>
              <small className="muted">Ya están conversando</small>
            </div>
            <span className="pipe-flow-arrow" aria-hidden="true">→</span>
            <div className="pipe-flow-step">
              <span className="pipe-step-num">3</span>
              <strong>Propuesta enviada</strong>
              <small className="muted">Ya conoce el precio</small>
            </div>
            <span className="pipe-flow-arrow" aria-hidden="true">→</span>
            <div className="pipe-flow-step">
              <span className="pipe-step-num">4</span>
              <strong>Negociación</strong>
              <small className="muted">Por confirmar compra</small>
            </div>
          </div>

          {canEdit ? (
            <div className="pipe-templates">
              <h3>Empieza en un clic</h3>
              <div className="pipe-template-grid">
                {QUICK_TEMPLATES.map((tpl) => (
                  <div key={tpl.name} className="pipe-template-card">
                    <div>
                      <strong>{tpl.name}</strong>
                      <p className="muted">{tpl.hint}</p>
                    </div>
                    <Button
                      small
                      busy={creatingTemplate === tpl.name}
                      disabled={creatingTemplate !== null}
                      onClick={() => void createFromTemplate(tpl)}
                    >
                      Usar plantilla
                    </Button>
                  </div>
                ))}
                <div className="pipe-template-card pipe-template-custom">
                  <div>
                    <strong>Crear embudo personalizado</strong>
                    <p className="muted">Elige tu propio nombre y ajusta las etapas después.</p>
                  </div>
                  <Button
                    small
                    variant="secondary"
                    disabled={creatingTemplate !== null}
                    onClick={() => setCreatingPipeline(true)}
                  >
                    Crear desde cero
                  </Button>
                </div>
              </div>
            </div>
          ) : (
            <Alert kind="info" title="Sin embudos configurados">
              Un administrador debe crear el primer embudo de ventas para comenzar a registrar
              oportunidades.
            </Alert>
          )}
        </section>
      )}

      {activePipeline && opportunities.loading && <Spinner label="Cargando oportunidades" />}
      {activePipeline && opportunities.error && (
        <Alert kind="error" title="No se pudieron cargar las oportunidades">
          {opportunities.error} <Button variant="secondary" small onClick={() => void opportunities.reload()}>Reintentar</Button>
        </Alert>
      )}
      {activePipeline && !opportunities.loading && !opportunities.error && (
        <div className={`sales-split${detailId || showGuide ? " has-context" : ""}`}>
        <section className={asList ? "pipe-board pipe-flat" : "pipe-board"} tabIndex={asList ? undefined : 0} aria-label={`Etapas del embudo ${activePipeline.name}`}>
          {activePipeline.stages.map((stage) => {
            const stageOpps = visibleOpps.filter((o) => o.stage_id === stage.id);
            const stageValue = summarizeMoney(stageOpps);
            const isDropTarget = dropStageId === stage.id;

            return (
              <div
                key={stage.id}
                className={`pipe-column pipe-color-${stage.color}${isDropTarget ? " pipe-column-drop" : ""}`}
                onDragOver={(e) => {
                  if (!draggingOppId) return;
                  e.preventDefault();
                  if (dropStageId !== stage.id) setDropStageId(stage.id);
                }}
                onDragLeave={() => {
                  if (dropStageId === stage.id) setDropStageId(null);
                }}
                onDrop={(e) => {
                  e.preventDefault();
                  handleDropOnStage(stage.id);
                }}
              >
                <header className="pipe-col-head">
                  <div className="pipe-col-title">
                    <span className="pipe-stage-dot" aria-hidden="true" />
                    <div>
                      <strong>{stage.name}</strong>
                      <small className="muted pipe-col-value">
                        {stageValue ?? "Sin monto estimado"}
                      </small>
                    </div>
                  </div>
                  <StatusPill tone="muted">{stageOpps.length}</StatusPill>
                </header>

                {stageOpps.length === 0 ? (
                  <div className="pipe-col-empty">
                    {draggingOppId ? (
                      <small>Suelta para mover a esta etapa</small>
                    ) : (
                      <>
                        <small>Sin oportunidades en esta vista</small>
                        <Button small variant="ghost" icon="plus" onClick={() => setCreatingOpp(stage.id)}>
                          Añadir oportunidad
                        </Button>
                      </>
                    )}
                  </div>
                ) : (
                  <ul className="pipe-cards">
                    {stageOpps.map((opp) => {
                      const owner = members?.find((m) => m.user_id === opp.owner_user_id);
                      const isDragging = draggingOppId === opp.id;
                      return (
                        <li
                          key={opp.id}
                          className={`pipe-card${isDragging ? " pipe-card-dragging" : ""}`}
                          data-selected={detailId === opp.id || undefined}
                          draggable={!asList && opp.status === "open"}
                          onDragStart={() => setDraggingOppId(opp.id)}
                          onDragEnd={() => {
                            setDraggingOppId(null);
                            setDropStageId(null);
                          }}
                        >
                          <div className="pipe-card-top">
                            <button
                              type="button"
                              className="link-button pipe-card-title"
                              aria-expanded={detailId === opp.id}
                              onClick={(event) => {
                                selectionTrigger.current = event.currentTarget;
                                setSelection({ id: opp.id, pipelineId: activePipeline.id });
                              }}
                            >
                              {opp.title}
                            </button>
                            <StatusPill
                              tone={
                                opp.status === "won"
                                  ? "success"
                                  : opp.status === "lost"
                                    ? "danger"
                                    : "ice"
                              }
                            >
                              {OPPORTUNITY_STATUS_LABELS[opp.status]}
                            </StatusPill>
                          </div>

                          <div className="pipe-card-client">
                            <small className="muted">
                              <Link to={`/clientes/${opp.contact_id}`}>
                                {opp.contact_name || opp.contact_phone || "Cliente"}
                              </Link>
                              {opp.interest_item ? ` · ${opp.interest_item}` : ""}
                            </small>
                          </div>

                          <div className="pipe-card-meta">
                            <strong className="pipe-card-amount">
                              {opp.estimated_value != null
                                ? summarizeMoney([opp])
                                : "Sin monto"}
                            </strong>
                            <small className="muted">
                              {OPPORTUNITY_ORIGIN_LABELS[opp.origin]}
                              {owner ? ` · ${owner.full_name}` : ""}
                            </small>
                          </div>

                          {opp.expected_close_date && opp.status === "open" && (
                            <small className="muted">Cierre previsto · <time dateTime={opp.expected_close_date}>
                              {new Intl.DateTimeFormat("es", { day: "numeric", month: "short", timeZone: "UTC" })
                                .format(new Date(opp.expected_close_date))}
                            </time></small>
                          )}

                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>
            );
          })}
        </section>
          {detailId && (
            <OpportunityContext
              key={detailId}
              id={detailId}
              revision={detailRevision}
              stages={activePipeline.stages}
              busy={busyId === detailId}
              onMove={moveStage}
              onClose={closeDetail}
              onResolve={(opp, status) => {
                setCloseReason("");
                setClosingOpp({ opp, status });
              }}
            />
          )}
          {showGuide && (
            <SalesContextPanel title="Empieza a dar seguimiento" icon="layers" onClose={() => setShowEmptyGuide(false)}>
              {extraFiltersCount || filters.status !== "open" ? (
                <>
                  <p>No hay oportunidades que coincidan con esta vista.</p>
                  <Button variant="secondary" onClick={() => setFilters({ status: "open", owner_user_id: "", origin: "", q: "" })}>Restablecer filtros</Button>
                </>
              ) : (
                <>
                  <p>Abre una oportunidad desde el tablero para consultar su actividad, moverla de etapa o retomar el chat.</p>
                  <Button variant="secondary" onClick={() => setCreatingOpp("")}>Nueva oportunidad</Button>
                </>
              )}
            </SalesContextPanel>
          )}
        </div>
      )}

      {creatingPipeline && (
        <CreatePipelineModal
          onClose={() => setCreatingPipeline(false)}
          onSaved={(created) => {
            setCreatingPipeline(false);
            setSelectedPipelineId(created.id);
            void pipelines.reload();
          }}
        />
      )}

      {creatingOpp !== null && activePipeline && (
        <OpportunityCreateModal
          pipelines={list}
          defaultPipelineId={activePipeline.id}
          defaultStageId={creatingOpp || undefined}
          onClose={() => setCreatingOpp(null)}
          onSaved={(created) => {
            setCreatingOpp(null);
            setSelection({ id: created.id, pipelineId: created.pipeline_id });
            void opportunities.reload();
          }}
        />
      )}

      {managingStages && activePipeline && (
        <StagesModal
          pipeline={activePipeline}
          onClose={() => setManagingStages(false)}
          onChanged={() => void pipelines.reload()}
        />
      )}

      {closingOpp && (
        <Modal
          title={closingOpp.status === "won" ? "Marcar oportunidad como ganada" : "Marcar oportunidad como perdida"}
          onClose={() => setClosingOpp(null)}
        >
          <form
            className="pipe-form"
            onSubmit={(e) => {
              e.preventDefault();
              void confirmClose();
            }}
          >
            {closingOpp.status === "won" && (
              <Alert kind="info" title="Cierre comercial estimado">
                Marcar una oportunidad como ganada registra el avance comercial, pero no confirma un pago.
              </Alert>
            )}
            <TextField
              label="Motivo de cierre"
              required={closingOpp.status === "lost"}
              value={closeReason}
              placeholder={closingOpp.status === "won" ? "Ej. Cliente aprobó propuesta" : "Ej. Presupuesto / sin respuesta"}
              onChange={(e) => setCloseReason(e.target.value)}
            />
            <div className="pipe-actions">
              <Button type="button" variant="secondary" onClick={() => setClosingOpp(null)}>Cancelar</Button>
              <Button type="submit" busy={busyId === closingOpp.opp.id}>Confirmar</Button>
            </div>
          </form>
        </Modal>
      )}
    </main>
  );
}

function CreatePipelineModal({
  onClose,
  onSaved,
}: {
  onClose: () => void;
  onSaved: (p: SalesPipeline) => void;
}) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    if (!name.trim()) return;
    setSaving(true);
    setError(null);
    try {
      onSaved(await pipelinesApi.create({ name: name.trim(), description: description.trim() || null }));
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal title="Nuevo embudo de ventas" onClose={onClose}>
      <form
        className="pipe-form"
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        {error && <Alert kind="error" title="No pudimos crear el embudo">{error}</Alert>}
        <p className="muted">
          Se creará con 4 pasos iniciales (Nuevo prospecto, Contactado, Propuesta enviada y
          Negociación) que podrás cambiar en cualquier momento.
        </p>
        <TextField
          label="Nombre del embudo"
          value={name}
          required
          maxLength={120}
          placeholder="Ej. Ventas por WhatsApp"
          onChange={(e) => setName(e.target.value)}
        />
        <TextField
          label="Descripción (opcional)"
          value={description}
          maxLength={500}
          placeholder="Ej. Seguimiento de clientes interesados en catálogo"
          onChange={(e) => setDescription(e.target.value)}
        />
        <div className="pipe-actions">
          <Button type="button" variant="secondary" onClick={onClose}>Cancelar</Button>
          <Button type="submit" busy={saving}>Crear embudo</Button>
        </div>
      </form>
    </Modal>
  );
}

function StagesModal({
  pipeline,
  onClose,
  onChanged,
}: {
  pipeline: SalesPipeline;
  onClose: () => void;
  onChanged: () => void;
}) {
  const [name, setName] = useState("");
  const [color, setColor] = useState<StageColor>("blue");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function addStage() {
    if (!name.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await pipelinesApi.createStage(pipeline.id, { name: name.trim(), color });
      setName("");
      onChanged();
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title={`Etapas de ${pipeline.name}`} wide onClose={onClose}>
      <div className="pipe-form">
        {error && <Alert kind="error" title="Error en etapas">{error}</Alert>}
        <p className="muted">
          Cada etapa es una columna del tablero. Define los pasos por los que pasa un cliente antes
          de comprarte.
        </p>
        <form
          className="pipe-toolbar"
          onSubmit={(e) => {
            e.preventDefault();
            void addStage();
          }}
        >
          <TextField
            label="Nueva etapa"
            value={name}
            required
            maxLength={120}
            placeholder="Ej. Esperando pago"
            onChange={(e) => setName(e.target.value)}
          />
          <SelectField label="Color" value={color} onChange={(e) => setColor(e.target.value as StageColor)}>
            {(Object.entries(STAGE_COLOR_LABELS) as [StageColor, string][]).map(([k, label]) => (
              <option key={k} value={k}>{label}</option>
            ))}
          </SelectField>
          <Button small type="submit" busy={busy}>Agregar etapa</Button>
        </form>
        <ul className="pipe-cards">
          {pipeline.stages.map((s, idx) => (
            <li key={s.id} className="pipe-card pipe-card-top">
              <span>
                <strong>{idx + 1}. {s.name}</strong>{" "}
                <small className="muted">({STAGE_COLOR_LABELS[s.color]})</small>
              </span>
              <Button
                small
                variant="ghost"
                className="danger-text"
                disabled={busy}
                onClick={() =>
                  void pipelinesApi
                    .deleteStage(pipeline.id, s.id)
                    .then(onChanged)
                    .catch((r) => setError(errorText(r)))
                }
              >
                Eliminar
              </Button>
            </li>
          ))}
        </ul>
      </div>
    </Modal>
  );
}

function OpportunityContext({ id, revision, stages, busy, onMove, onClose, onResolve }: {
  id: string;
  revision?: string;
  stages: SalesPipeline["stages"];
  busy: boolean;
  onMove: (opp: SalesOpportunity, stageId: string) => Promise<void>;
  onClose: () => void;
  onResolve: (opp: OpportunityDetail, status: "won" | "lost") => void;
}) {
  const detail = useResource(() => pipelinesApi.getOpportunity(id), [id, revision]);
  const opp: OpportunityDetail | null = detail.data;
  const stage = stages.find((item) => item.id === opp?.stage_id);
  const events = opp?.events ?? [];

  return (
    <SalesContextPanel title={opp?.title ?? "Detalle de oportunidad"} icon="layers" onClose={onClose} focusOnOpen>
      {detail.loading && <Spinner label="Cargando oportunidad" />}
      {detail.error && <Alert kind="error" title="No se pudo cargar el detalle">
        {detail.error} <Button small variant="secondary" onClick={() => void detail.reload()}>Reintentar</Button>
      </Alert>}
      {opp && (
        <>
          <div className="sales-context-value">
            <strong>{summarizeMoney([opp]) ?? "Sin monto"}</strong>
            <StatusPill tone={opp.status === "won" ? "success" : opp.status === "lost" ? "danger" : "ice"}>
              {OPPORTUNITY_STATUS_LABELS[opp.status]}
            </StatusPill>
          </div>
          <dl className="sales-context-facts">
            <div><dt>Cliente</dt><dd><Link to={`/clientes/${opp.contact_id}`}>{opp.contact_name || opp.contact_phone || "Ver ficha"}</Link></dd></div>
            {stage && <div><dt>Etapa</dt><dd>{stage.name}</dd></div>}
            {opp.interest_item && <div><dt>Interés</dt><dd>{opp.interest_item}</dd></div>}
            <div><dt>Origen</dt><dd>{OPPORTUNITY_ORIGIN_LABELS[opp.origin]}</dd></div>
            {opp.close_reason && <div><dt>Motivo de cierre</dt><dd>{opp.close_reason}</dd></div>}
          </dl>
          <div className="sales-context-actions">
            {opp.conversation_id && (
              <Link to={`/bandeja/${opp.conversation_id}`} className="btn btn-primary">
                <Icon name="chat" size={17} /> Abrir conversación
              </Link>
            )}
            {opp.status === "open" && stage && stages.length > 1 && (
              <SelectField label="Mover a etapa" value={opp.stage_id} disabled={busy || detail.loading}
                onChange={(event) => void onMove(opp, event.target.value)}>
                {stages.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
              </SelectField>
            )}
          </div>
          <section className="sales-context-history" aria-label="Actividad de la oportunidad">
            <h3>Actividad reciente</h3>
            {events.length === 0 ? <p>Todavía no hay actividad registrada.</p> : (
              <ol>
                {[...events].sort((a, b) => b.created_at.localeCompare(a.created_at)).map((event) => (
                  <li key={event.id}>
                    <Icon name="clock" size={15} />
                    <div>
                      <strong>{EVENT_TYPE_LABELS[event.event_type] ?? event.event_type}</strong>
                      {event.note && <p>{event.note}</p>}
                      <small>{dateTime(event.created_at)} ? {EVENT_SOURCE_LABELS[event.source] ?? event.source}</small>
                    </div>
                  </li>
                ))}
              </ol>
            )}
          </section>
          {opp.status === "open" && (
            <div className="sales-actions">
              <Button variant="secondary" small disabled={busy || detail.loading} onClick={() => onResolve(opp, "won")}>Marcar ganada</Button>
              <Button variant="ghost" small disabled={busy || detail.loading} onClick={() => onResolve(opp, "lost")}>Marcar perdida</Button>
            </div>
          )}
        </>
      )}
    </SalesContextPanel>
  );
}
