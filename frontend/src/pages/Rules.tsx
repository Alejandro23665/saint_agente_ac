import { useState } from "react";

import {
  INTENT_OPTIONS,
  rulesApi,
  TOOL_LABELS,
  TRIGGER_LABELS,
} from "../api/rules";
import type { AutomationRule, SimulationResult } from "../api/rules";
import { useRole } from "../auth/session";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { EmptyState, Spinner, StatusPill } from "../components/Feedback";
import { SelectField, TextField } from "../components/Field";
import { ContextSplit, SalesContextPanel } from "../components/SalesContextPanel";
import { Modal } from "../components/Modal";
import { RuleEditor } from "../components/RuleEditor";
import { dateTime } from "../lib/format";
import { errorText, useResource } from "../lib/useResource";
import "./rules.css";

const EXEC_STATUS_LABEL = {
  executed: "Ejecutada",
  pending_confirmation: "Pendiente de confirmación",
  approved: "Aprobada",
  rejected: "Rechazada",
  skipped: "Omitida",
  failed: "Falló",
} as const;

export function Rules() {
  const { canEdit } = useRole();
  const [tab, setTab] = useState<"rules" | "executions">("rules");
  const [editing, setEditing] = useState<AutomationRule | "new" | null>(null);
  const [simulating, setSimulating] = useState<AutomationRule | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const list = useResource(rulesApi.list);
  const executions = useResource(() => rulesApi.executions(), [tab]);

  async function toggleRule(rule: AutomationRule) {
    setBusyId(rule.id);
    setError(null);
    try {
      await rulesApi.update(rule.id, { is_active: !rule.is_active });
      await list.reload();
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setBusyId(null);
    }
  }

  async function removeRule(rule: AutomationRule) {
    setBusyId(rule.id);
    setError(null);
    try {
      await rulesApi.remove(rule.id);
      await list.reload();
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setBusyId(null);
    }
  }

  async function decideExecution(id: string, approve: boolean) {
    setBusyId(id);
    setError(null);
    try {
      if (approve) await rulesApi.approveExecution(id);
      else await rulesApi.rejectExecution(id);
      await executions.reload();
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setBusyId(null);
    }
  }

  return (
    <main className="page rules-page">
      <header className="page-head rules-head">
        <div>
          <h1>Motor de reglas y acciones</h1>
          <p>Define flujos CUANDO → ENTONCES con validación, prioridad y auditoría.</p>
        </div>
        {canEdit && (
          <Button icon="plus" onClick={() => setEditing("new")}>
            Nueva regla
          </Button>
        )}
      </header>

      <div className="segmented" role="group" aria-label="Secciones de reglas">
        <button type="button" aria-pressed={tab === "rules"} onClick={() => setTab("rules")}>
          Reglas ({list.data?.length ?? 0})
        </button>
        <button type="button" aria-pressed={tab === "executions"} onClick={() => setTab("executions")}>
          Registro de ejecuciones
        </button>
      </div>

      {error && <Alert kind="error" title="No pudimos completar la acción">{error}</Alert>}

      <ContextSplit context={simulating ? (
        <RuleSimulatorPanel key={simulating.id} rule={simulating} onClose={() => setSimulating(null)} />
      ) : <SalesContextPanel title="Simula antes de activar" icon="settings">
        <p>Selecciona Simular en una regla para revisar qué acciones ejecutaría con un mensaje de ejemplo.</p>
      </SalesContextPanel>}>
      {tab === "rules" && (
        <section className="card">
          {list.loading && <Spinner label="Cargando reglas" />}
          {list.error && <Alert kind="error" title="No pudimos cargar las reglas">{list.error}</Alert>}
          {list.data?.length === 0 && (
            <EmptyState
              icon="settings"
              title="Aún no hay reglas configuradas"
            >
              Crea tu primera regla CUANDO → ENTONCES para etiquetar clientes, crear tareas o derivar a un asesor.
            </EmptyState>
          )}
          {!!list.data?.length && (
            <ul className="rules-list" aria-label="Reglas configuradas">
              {list.data.map((rule) => (
                <li key={rule.id} className="rules-item">
                  <div className="rules-item-main">
                    <div className="rules-item-title">
                      <strong>{rule.name}</strong>
                      <StatusPill tone={rule.is_active ? "success" : "muted"}>
                        {rule.is_active ? "Activa" : "Inactiva"}
                      </StatusPill>
                      <StatusPill tone="ice">Prioridad {rule.priority}</StatusPill>
                    </div>
                    {rule.description && <p className="muted">{rule.description}</p>}
                    <small className="muted">
                      CUANDO: {TRIGGER_LABELS[rule.trigger_type]} ({rule.condition_logic === "all" ? "Y" : "O"}) →
                      ENTONCES: {rule.actions.map((a) => TOOL_LABELS[a.tool] ?? a.tool).join(", ")}
                    </small>
                  </div>
                  <div className="rules-item-actions">
                    <Button small variant="secondary" onClick={() => setSimulating(rule)}>
                      Simular
                    </Button>
                    {canEdit && (
                      <>
                        <Button small variant="secondary" busy={busyId === rule.id} onClick={() => void toggleRule(rule)}>
                          {rule.is_active ? "Desactivar" : "Activar"}
                        </Button>
                        <Button small variant="secondary" onClick={() => setEditing(rule)}>
                          Editar
                        </Button>
                        <Button small variant="ghost" className="danger-text" busy={busyId === rule.id} onClick={() => void removeRule(rule)}>
                          Eliminar
                        </Button>
                      </>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {tab === "executions" && (
        <section className="card">
          {executions.loading && <Spinner label="Cargando ejecuciones" />}
          {executions.error && <Alert kind="error" title="No pudimos cargar las ejecuciones">{executions.error}</Alert>}
          {executions.data?.length === 0 && (
            <EmptyState icon="clock" title="Sin ejecuciones registradas" />
          )}
          {!!executions.data?.length && (
            <ul className="rules-list" aria-label="Ejecuciones de reglas">
              {executions.data.map((exec) => (
                <li key={exec.id} className="rules-item">
                  <div className="rules-item-main">
                    <div className="rules-item-title">
                      <StatusPill
                        tone={
                          exec.status === "executed" || exec.status === "approved"
                            ? "success"
                            : exec.status === "pending_confirmation"
                              ? "warn"
                              : exec.status === "failed" || exec.status === "rejected"
                                ? "danger"
                                : "muted"
                        }
                      >
                        {EXEC_STATUS_LABEL[exec.status]}
                      </StatusPill>
                      <small className="muted">{dateTime(exec.created_at)} · {exec.trigger_event}</small>
                    </div>
                    {exec.error && <p className="danger-text">{exec.error}</p>}
                  </div>
                  {canEdit && exec.status === "pending_confirmation" && (
                    <div className="rules-item-actions">
                      <Button small busy={busyId === exec.id} onClick={() => void decideExecution(exec.id, true)}>
                        Aprobar
                      </Button>
                      <Button small variant="ghost" className="danger-text" busy={busyId === exec.id} onClick={() => void decideExecution(exec.id, false)}>
                        Rechazar
                      </Button>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      </ContextSplit>
      {editing && (
        <Modal
          title={editing === "new" ? "Nueva regla" : `Editar: ${editing.name}`}
          wide
          onClose={() => setEditing(null)}
        >
          <RuleEditor
            rule={editing === "new" ? undefined : editing}
            cancel={() => setEditing(null)}
            saved={() => {
              setEditing(null);
              void list.reload();
            }}
          />
        </Modal>
      )}

    </main>
  );
}

function RuleSimulatorPanel({ rule, onClose }: { rule: AutomationRule; onClose: () => void }) {
  const customIntents = useResource(rulesApi.intentOptions);
  const [messageText, setMessageText] = useState("¿Cuál es el precio?");
  const [intent, setIntent] = useState("price");
  const [sentiment, setSentiment] = useState<"positive" | "neutral" | "negative">("neutral");
  const [channel, setChannel] = useState<"whatsapp" | "instagram">("whatsapp");
  const [isFirst, setIsFirst] = useState(false);
  const [openNow, setOpenNow] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<SimulationResult | null>(null);

  async function runSimulation() {
    setBusy(true);
    setError(null);
    try {
      setResult(
        await rulesApi.simulate(rule.id, {
          message_text: messageText,
          is_first_message: isFirst,
          intent,
          sentiment,
          channel,
          business_open: openNow,
          conversation_status: "open",
          conversation_mode: "bot",
          tag_ids: [],
          customer: {},
          inactivity_minutes: rule.inactivity_minutes ?? 0,
        }),
      );
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setBusy(false);
    }
  }

  return (
    <SalesContextPanel focusOnOpen icon="settings" title={`Simular: ${rule.name}`} onClose={onClose}>
      <div className="rules-form">
        <p className="muted">Prueba sin efectos reales: no envía mensajes ni modifica clientes.</p>
        {error && <Alert kind="error" title="Error al simular">{error}</Alert>}
        <div className="rules-grid">
          <TextField label="Mensaje de prueba" value={messageText} onChange={(e) => setMessageText(e.target.value)} />
          <SelectField label="Intención" value={intent} onChange={(e) => setIntent(e.target.value)}>
            {Object.entries({ ...INTENT_OPTIONS, ...customIntents.data }).map(([key, label]) => (
              <option key={key} value={key}>{label}</option>
            ))}
          </SelectField>
          <SelectField label="Sentimiento" value={sentiment} onChange={(e) => setSentiment(e.target.value as typeof sentiment)}>
            <option value="positive">Positivo</option>
            <option value="neutral">Neutral</option>
            <option value="negative">Negativo</option>
          </SelectField>
          <SelectField label="Canal" value={channel} onChange={(e) => setChannel(e.target.value as typeof channel)}>
            <option value="whatsapp">WhatsApp</option>
            <option value="instagram">Instagram</option>
          </SelectField>
        </div>
        <div className="rules-checks">
          <label className="check">
            <input type="checkbox" checked={isFirst} onChange={(e) => setIsFirst(e.target.checked)} />
            Primer mensaje
          </label>
          <label className="check">
            <input type="checkbox" checked={openNow} onChange={(e) => setOpenNow(e.target.checked)} />
            Dentro de horario
          </label>
        </div>
        <div className="rules-actions-bar">
          <Button type="button" variant="secondary" onClick={onClose}>Cerrar</Button>
          <Button type="button" busy={busy} onClick={() => void runSimulation()}>Ejecutar simulación</Button>
        </div>
        {result && (
          <div className="rules-sim-result">
            <StatusPill tone={result.matched ? "success" : "muted"}>
              {result.matched ? "Coincide — se ejecutaría" : "No coincide"}
            </StatusPill>
            {result.blocked_reason && <p className="muted">{result.blocked_reason}</p>}
            {result.planned_actions.length > 0 && (
              <ul>
                {result.planned_actions.map((act, i) => (
                  <li key={i}>
                    <strong>{act.label}</strong>
                    {act.requires_confirmation ? " (requiere confirmación humana)" : ""}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </div>
    </SalesContextPanel>
  );
}
