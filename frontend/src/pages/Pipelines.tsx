import { useState } from "react";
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
import { EmptyState, Spinner, StatusPill } from "../components/Feedback";
import { SelectField, TextField } from "../components/Field";
import { Modal } from "../components/Modal";
import { OpportunityCreateModal } from "../components/OpportunityModal";
import { useDashboard } from "../layout/dashboard";
import { dateTime } from "../lib/format";
import { errorText, useResource } from "../lib/useResource";
import "./pipelines.css";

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
  const [creatingPipeline, setCreatingPipeline] = useState(false);
  const [creatingOpp, setCreatingOpp] = useState(false);
  const [managingStages, setManagingStages] = useState(false);
  const [detailId, setDetailId] = useState<string | null>(null);
  const [closingOpp, setClosingOpp] = useState<{ opp: SalesOpportunity; status: "won" | "lost" } | null>(null);
  const [closeReason, setCloseReason] = useState("");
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

  return (
    <main className="page pipe-page">
      <header className="page-head pipe-head">
        <div>
          <h1>Embudos de ventas</h1>
          <p>Organiza prospectos, etapas y oportunidades comerciales sin perder trazabilidad con tus chats.</p>
        </div>
        <div className="pipe-actions">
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
            <Button icon="plus" onClick={() => setCreatingOpp(true)}>
              Nueva oportunidad
            </Button>
          )}
        </div>
      </header>

      {error && <Alert kind="error" title="Error en embudos">{error}</Alert>}

      <section className="card pipe-toolbar">
        <SelectField
          label="Embudo"
          value={activePipeline?.id ?? ""}
          onChange={(e) => setSelectedPipelineId(e.target.value)}
        >
          {list.length === 0 && <option value="">Sin embudos</option>}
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
        <TextField
          label="Buscar"
          type="search"
          placeholder="Título, producto o cliente"
          value={filters.q}
          onChange={(e) => setFilters((f) => ({ ...f, q: e.target.value }))}
        />
        {canEdit && activePipeline && (
          <Button
            small
            variant="ghost"
            busy={busyId === activePipeline.id}
            onClick={() => void archivePipeline(activePipeline)}
          >
            Archivar embudo
          </Button>
        )}
      </section>

      {pipelines.loading && <Spinner label="Cargando embudos" />}
      {!pipelines.loading && !activePipeline && (
        <section className="card">
          <EmptyState icon="package" title="Aún no tienes embudos de ventas">
            Crea tu primer embudo para organizar oportunidades por etapas y medir avances comerciales.
          </EmptyState>
        </section>
      )}

      {activePipeline && (
        <section className="pipe-board" aria-label={`Tablero del embudo ${activePipeline.name}`}>
          {activePipeline.stages.map((stage) => {
            const stageOpps = (opportunities.data ?? []).filter((o) => o.stage_id === stage.id);
            return (
              <div key={stage.id} className={`pipe-column pipe-color-${stage.color}`}>
                <header className="pipe-col-head">
                  <strong>{stage.name}</strong>
                  <StatusPill tone="muted">{stageOpps.length}</StatusPill>
                </header>
                <ul className="pipe-cards">
                  {stageOpps.map((opp) => {
                    const owner = members?.find((m) => m.user_id === opp.owner_user_id);
                    return (
                      <li key={opp.id} className="pipe-card">
                        <div className="pipe-card-top">
                          <button type="button" className="link-button pipe-card-title" onClick={() => setDetailId(opp.id)}>
                            {opp.title}
                          </button>
                          <StatusPill
                            tone={opp.status === "won" ? "success" : opp.status === "lost" ? "danger" : "ice"}
                          >
                            {OPPORTUNITY_STATUS_LABELS[opp.status]}
                          </StatusPill>
                        </div>
                        <small className="muted">
                          <Link to={`/clientes/${opp.contact_id}`}>{opp.contact_name || opp.contact_phone || "Cliente"}</Link>
                          {opp.interest_item ? ` · ${opp.interest_item}` : ""}
                        </small>
                        <div className="pipe-card-meta">
                          {opp.estimated_value != null && (
                            <strong>{opp.currency} {opp.estimated_value}</strong>
                          )}
                          <small className="muted">{owner?.full_name ?? "Sin responsable"}</small>
                        </div>
                        {opp.status === "open" && (
                          <div className="pipe-card-controls">
                            <SelectField
                              label="Mover etapa"
                              value={opp.stage_id}
                              disabled={busyId === opp.id}
                              onChange={(e) => void moveStage(opp, e.target.value)}
                            >
                              {activePipeline.stages.map((s) => (
                                <option key={s.id} value={s.id}>{s.name}</option>
                              ))}
                            </SelectField>
                            <div className="pipe-actions">
                              <Button
                                small
                                variant="secondary"
                                onClick={() => {
                                  setClosingOpp({ opp, status: "won" });
                                  setCloseReason("");
                                }}
                              >
                                Ganada
                              </Button>
                              <Button
                                small
                                variant="ghost"
                                className="danger-text"
                                onClick={() => {
                                  setClosingOpp({ opp, status: "lost" });
                                  setCloseReason("");
                                }}
                              >
                                Perdida
                              </Button>
                            </div>
                          </div>
                        )}
                      </li>
                    );
                  })}
                </ul>
              </div>
            );
          })}
        </section>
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

      {creatingOpp && activePipeline && (
        <OpportunityCreateModal
          pipelines={list}
          defaultPipelineId={activePipeline.id}
          onClose={() => setCreatingOpp(false)}
          onSaved={() => {
            setCreatingOpp(false);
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

      {detailId && (
        <OpportunityDetailModal
          id={detailId}
          onClose={() => setDetailId(null)}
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
        <TextField label="Nombre del embudo" value={name} required maxLength={120} onChange={(e) => setName(e.target.value)} />
        <TextField label="Descripción (opcional)" value={description} maxLength={500} onChange={(e) => setDescription(e.target.value)} />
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
        <form
          className="pipe-toolbar"
          onSubmit={(e) => {
            e.preventDefault();
            void addStage();
          }}
        >
          <TextField label="Nueva etapa" value={name} required maxLength={120} onChange={(e) => setName(e.target.value)} />
          <SelectField label="Color" value={color} onChange={(e) => setColor(e.target.value as StageColor)}>
            {(Object.entries(STAGE_COLOR_LABELS) as [StageColor, string][]).map(([k, label]) => (
              <option key={k} value={k}>{label}</option>
            ))}
          </SelectField>
          <Button small type="submit" busy={busy}>Agregar etapa</Button>
        </form>
        <ul className="pipe-cards">
          {pipeline.stages.map((s) => (
            <li key={s.id} className="pipe-card pipe-card-top">
              <span><strong>{s.name}</strong> <small className="muted">({STAGE_COLOR_LABELS[s.color]})</small></span>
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

function OpportunityDetailModal({ id, onClose }: { id: string; onClose: () => void }) {
  const detail = useResource(() => pipelinesApi.getOpportunity(id), [id]);
  const opp: OpportunityDetail | null = detail.data;
  return (
    <Modal title={opp ? opp.title : "Detalle de oportunidad"} wide onClose={onClose}>
      {detail.loading && <Spinner label="Cargando oportunidad" />}
      {detail.error && <Alert kind="error" title="Error">{detail.error}</Alert>}
      {opp && (
        <div className="pipe-form">
          <div className="pipe-grid">
            <div><small className="muted">Estado</small><p>{OPPORTUNITY_STATUS_LABELS[opp.status]}</p></div>
            <div><small className="muted">Valor estimado</small><p>{opp.estimated_value != null ? `${opp.currency} ${opp.estimated_value}` : "—"}</p></div>
            <div><small className="muted">Origen</small><p>{OPPORTUNITY_ORIGIN_LABELS[opp.origin]}</p></div>
            <div><small className="muted">Motivo de cierre</small><p>{opp.close_reason || "—"}</p></div>
          </div>
          <h3>Historial de cambios</h3>
          <ul className="pipe-cards">
            {opp.events.map((ev) => (
              <li key={ev.id} className="pipe-card">
                <strong>{ev.event_type}</strong>
                {ev.note && <p>{ev.note}</p>}
                <small className="muted">{dateTime(ev.created_at)} · origen: {ev.source}</small>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Modal>
  );
}
