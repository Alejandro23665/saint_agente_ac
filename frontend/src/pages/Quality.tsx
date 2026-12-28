import { useState } from "react";

import { agentApi } from "../api/agent";
import { qaApi } from "../api/qa";
import type {
  EvaluationRunDetail,
  IssueCategory,
  ProposalKind,
  QATestCase,
  Rating,
  VersionComparison,
} from "../api/qa";
import { useRole } from "../auth/session";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { EmptyState, Spinner, StatusPill } from "../components/Feedback";
import { SelectField, TextArea, TextField } from "../components/Field";
import { Modal } from "../components/Modal";
import { dateTime } from "../lib/format";
import { errorText, useResource } from "../lib/useResource";
import "./quality.css";

function csvList(value: string): string[] {
  return value
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

export function Quality() {
  const { canEdit } = useRole();
  const [tab, setTab] = useState<"cases" | "evaluations" | "improvements">("cases");
  const [creatingCase, setCreatingCase] = useState(false);
  const [creatingProposal, setCreatingProposal] = useState(false);
  const [selectedRun, setSelectedRun] = useState<EvaluationRunDetail | null>(null);
  const [useJudge, setUseJudge] = useState(false);
  const [targetVersion, setTargetVersion] = useState<string>("");
  const [versionA, setVersionA] = useState<string>("");
  const [versionB, setVersionB] = useState<string>("");
  const [comparison, setComparison] = useState<VersionComparison | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const cases = useResource(qaApi.cases);
  const runs = useResource(qaApi.evaluations);
  const versions = useResource(agentApi.versions);
  const feedback = useResource(() => qaApi.feedback());
  const proposals = useResource(() => qaApi.proposals());

  // Form estados para feedback rápido
  const [fbRating, setFbRating] = useState<Rating>("needs_work");
  const [fbCategory, setFbCategory] = useState<IssueCategory>("missing_knowledge");
  const [fbComment, setFbComment] = useState("");
  const [fbGap, setFbGap] = useState("");

  async function runCases(testCaseIds?: string[]) {
    setBusy(testCaseIds?.length === 1 ? testCaseIds[0] : "batch");
    setError(null);
    try {
      const detail = await qaApi.runEvaluation({
        test_case_ids: testCaseIds,
        agent_version: targetVersion ? Number(targetVersion) : undefined,
        use_llm_judge: useJudge,
      });
      setSelectedRun(detail);
      await runs.reload();
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setBusy(null);
    }
  }

  async function handleCompare() {
    if (!versionA || !versionB) return;
    setBusy("compare");
    setError(null);
    try {
      setComparison(await qaApi.compare(Number(versionA), Number(versionB)));
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setBusy(null);
    }
  }

  async function restoreVersion(version: number) {
    setBusy(`restore-${version}`);
    setError(null);
    try {
      await agentApi.restore(version);
      await versions.reload();
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setBusy(null);
    }
  }

  async function submitFeedback() {
    setBusy("feedback");
    setError(null);
    try {
      await qaApi.addFeedback({
        rating: fbRating,
        issue_category: fbCategory,
        comment: fbComment.trim() || undefined,
        missing_knowledge_topic: fbGap.trim() || undefined,
      });
      setFbComment("");
      setFbGap("");
      await feedback.reload();
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setBusy(null);
    }
  }

  async function reviewProposal(id: string, approve: boolean) {
    setBusy(id);
    setError(null);
    try {
      if (approve) await qaApi.approveProposal(id);
      else await qaApi.rejectProposal(id);
      await Promise.all([proposals.reload(), versions.reload()]);
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setBusy(null);
    }
  }

  return (
    <main className="page qa-page">
      <header className="page-head qa-head">
        <div>
          <h1>Control de calidad del agente</h1>
          <p>Banco de pruebas sin efectos reales, comparación de versiones y mejora continua supervisada.</p>
        </div>
        {canEdit && (
          <div className="qa-actions">
            <Button variant="secondary" onClick={() => setCreatingProposal(true)}>
              Proponer mejora
            </Button>
            <Button icon="plus" onClick={() => setCreatingCase(true)}>
              Nuevo caso de prueba
            </Button>
          </div>
        )}
      </header>

      <div className="segmented" role="group" aria-label="Secciones de calidad">
        <button type="button" aria-pressed={tab === "cases"} onClick={() => setTab("cases")}>
          Banco de pruebas ({cases.data?.length ?? 0})
        </button>
        <button type="button" aria-pressed={tab === "evaluations"} onClick={() => setTab("evaluations")}>
          Evaluaciones y versiones ({runs.data?.length ?? 0})
        </button>
        <button type="button" aria-pressed={tab === "improvements"} onClick={() => setTab("improvements")}>
          Calificaciones y mejoras ({proposals.data?.length ?? 0})
        </button>
      </div>

      {error && <Alert kind="error" title="Error en control de calidad">{error}</Alert>}

      {tab === "cases" && (
        <section className="card qa-section">
          <div className="qa-toolbar">
            <SelectField
              label="Versión a evaluar"
              value={targetVersion}
              onChange={(e) => setTargetVersion(e.target.value)}
            >
              <option value="">Versión actual</option>
              {(versions.data ?? []).map((v) => (
                <option key={v.version} value={String(v.version)}>
                  v{v.version}{v.is_current ? " (actual)" : ""}
                </option>
              ))}
            </SelectField>
            <label className="check">
              <input type="checkbox" checked={useJudge} onChange={(e) => setUseJudge(e.target.checked)} />
              Incluir evaluación por juez IA (adicional a checks deterministas)
            </label>
            {canEdit && (
              <Button
                busy={busy === "batch"}
                disabled={!cases.data?.length || busy !== null}
                onClick={() => void runCases()}
              >
                Ejecutar lote completo
              </Button>
            )}
          </div>

          {cases.loading && <Spinner label="Cargando casos de prueba" />}
          {cases.data?.length === 0 && (
            <EmptyState icon="shield" title="Aún no hay casos de prueba">
              Crea casos con mensajes de entrada y criterios esperados/prohibidos para detectar regresiones.
            </EmptyState>
          )}
          {!!cases.data?.length && (
            <ul className="qa-list" aria-label="Casos de prueba">
              {cases.data.map((tc) => (
                <li key={tc.id} className="qa-item">
                  <div className="qa-item-main">
                    <div className="qa-row">
                      <strong>{tc.name}</strong>
                      <StatusPill tone="ice">{tc.channel}</StatusPill>
                    </div>
                    {tc.expected_behavior && <small className="muted">Esperado: {tc.expected_behavior}</small>}
                    <small className="muted">
                      Mensaje: “{tc.input_messages[tc.input_messages.length - 1]?.content ?? ""}”
                    </small>
                  </div>
                  {canEdit && (
                    <div className="qa-actions">
                      <Button
                        small
                        variant="secondary"
                        busy={busy === tc.id}
                        disabled={busy !== null}
                        onClick={() => void runCases([tc.id])}
                      >
                        Ejecutar
                      </Button>
                      <Button
                        small
                        variant="ghost"
                        className="danger-text"
                        disabled={busy !== null}
                        onClick={() =>
                          void qaApi.deleteCase(tc.id).then(() => void cases.reload()).catch((r) => setError(errorText(r)))
                        }
                      >
                        Eliminar
                      </Button>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}

          {selectedRun && <RunResultsPanel run={selectedRun} />}
        </section>
      )}

      {tab === "evaluations" && (
        <div className="qa-section">
          <section className="card qa-section">
            <h2>Comparar versiones del agente</h2>
            <div className="qa-toolbar">
              <SelectField label="Versión base (A)" value={versionA} onChange={(e) => setVersionA(e.target.value)}>
                <option value="">Selecciona versión</option>
                {(versions.data ?? []).map((v) => (
                  <option key={v.version} value={String(v.version)}>v{v.version}</option>
                ))}
              </SelectField>
              <SelectField label="Versión nueva (B)" value={versionB} onChange={(e) => setVersionB(e.target.value)}>
                <option value="">Selecciona versión</option>
                {(versions.data ?? []).map((v) => (
                  <option key={v.version} value={String(v.version)}>v{v.version}</option>
                ))}
              </SelectField>
              <Button
                variant="secondary"
                busy={busy === "compare"}
                disabled={!versionA || !versionB}
                onClick={() => void handleCompare()}
              >
                Comparar
              </Button>
            </div>
            {comparison && (
              <div className="qa-compare-box">
                <p>
                  <strong>v{comparison.version_a}</strong> ({comparison.pass_rate_a != null ? `${Math.round(comparison.pass_rate_a * 100)}%` : "sin datos"})
                  {" vs "}
                  <strong>v{comparison.version_b}</strong> ({comparison.pass_rate_b != null ? `${Math.round(comparison.pass_rate_b * 100)}%` : "sin datos"})
                </p>
                {comparison.regressions.length > 0 && (
                  <Alert kind="warn" title="Regresiones detectadas">
                    {comparison.regressions.join(", ")}
                  </Alert>
                )}
                {comparison.improvements.length > 0 && (
                  <p className="muted">Mejoras: {comparison.improvements.join(", ")}</p>
                )}
              </div>
            )}
          </section>

          <section className="card qa-section">
            <h2>Historial de evaluaciones</h2>
            {runs.loading && <Spinner label="Cargando historial" />}
            {runs.data?.length === 0 && <EmptyState icon="clock" title="Sin evaluaciones ejecutadas" />}
            {!!runs.data?.length && (
              <ul className="qa-list" aria-label="Historial de evaluaciones">
                {runs.data.map((run) => (
                  <li key={run.id} className="qa-item">
                    <div className="qa-item-main">
                      <div className="qa-row">
                        <strong>Versión v{run.agent_version}</strong>
                        <StatusPill tone={run.failed_cases === 0 ? "success" : "warn"}>
                          {run.passed_cases}/{run.total_cases} aprobados
                        </StatusPill>
                        <StatusPill tone="muted">
                          {run.judge_mode === "deterministic_and_llm" ? "Determinista + Juez IA" : "Solo determinista"}
                        </StatusPill>
                      </div>
                      <small className="muted">
                        {dateTime(run.created_at)} · {run.avg_latency_ms} ms promedio · {run.total_input_tokens + run.total_output_tokens} tokens
                      </small>
                    </div>
                    <Button
                      small
                      variant="secondary"
                      onClick={() =>
                        void qaApi.getEvaluation(run.id).then(setSelectedRun).catch((r) => setError(errorText(r)))
                      }
                    >
                      Ver detalle
                    </Button>
                  </li>
                ))}
              </ul>
            )}
            {selectedRun && <RunResultsPanel run={selectedRun} />}
          </section>

          {canEdit && !!versions.data?.length && (
            <section className="card qa-section">
              <h2>Versiones del agente (restauración)</h2>
              <ul className="qa-list">
                {versions.data.map((v) => (
                  <li key={v.version} className="qa-item">
                    <div className="qa-item-main">
                      <div className="qa-row">
                        <strong>Versión v{v.version}</strong>
                        {v.is_current && <StatusPill tone="success">Activa</StatusPill>}
                      </div>
                      <small className="muted">{dateTime(v.created_at)} · {v.created_by ?? "Sistema"}</small>
                    </div>
                    {!v.is_current && (
                      <Button
                        small
                        variant="secondary"
                        busy={busy === `restore-${v.version}`}
                        onClick={() => void restoreVersion(v.version)}
                      >
                        Restaurar v{v.version}
                      </Button>
                    )}
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      )}

      {tab === "improvements" && (
        <div className="qa-section">
          <section className="card qa-section">
            <h2>Calificar respuesta / reportar brecha de conocimiento</h2>
            <form
              className="qa-form"
              onSubmit={(e) => {
                e.preventDefault();
                void submitFeedback();
              }}
            >
              <div className="qa-grid">
                <SelectField label="Calificación" value={fbRating} onChange={(e) => setFbRating(e.target.value as Rating)}>
                  <option value="good">Buena</option>
                  <option value="needs_work">Por mejorar</option>
                  <option value="bad">Problemática</option>
                </SelectField>
                <SelectField label="Categoría" value={fbCategory} onChange={(e) => setFbCategory(e.target.value as IssueCategory)}>
                  <option value="missing_knowledge">Falta conocimiento</option>
                  <option value="inaccurate">Información inexacta</option>
                  <option value="hallucination">Posible respuesta inventada</option>
                  <option value="tone">Tono / comunicación</option>
                  <option value="policy">Políticas</option>
                  <option value="handoff">Transferencia a asesor</option>
                  <option value="other">Otro</option>
                </SelectField>
              </div>
              <TextField
                label="Tema faltante en conocimiento (opcional)"
                value={fbGap}
                placeholder="Ej. Política de devoluciones internacionales"
                onChange={(e) => setFbGap(e.target.value)}
              />
              <TextArea
                label="Observación del asesor"
                value={fbComment}
                placeholder="Qué respondió el agente y qué debería mejorar"
                onChange={(e) => setFbComment(e.target.value)}
              />
              <div>
                <Button small type="submit" busy={busy === "feedback"}>Registrar observación</Button>
              </div>
            </form>
            {!!feedback.data?.length && (
              <ul className="qa-list">
                {feedback.data.map((item) => (
                  <li key={item.id} className="qa-item">
                    <div className="qa-item-main">
                      <div className="qa-row">
                        <StatusPill tone={item.rating === "good" ? "success" : item.rating === "bad" ? "danger" : "warn"}>
                          {item.rating === "good" ? "Buena" : item.rating === "bad" ? "Problemática" : "Por mejorar"}
                        </StatusPill>
                        {item.issue_category && <StatusPill tone="muted">{item.issue_category}</StatusPill>}
                      </div>
                      {item.comment && <p>{item.comment}</p>}
                      {item.missing_knowledge_topic && (
                        <small className="muted">Brecha de conocimiento: {item.missing_knowledge_topic}</small>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="card qa-section">
            <h2>Propuestas de mejora (requieren aprobación humana)</h2>
            <p className="muted">
              El agente nunca modifica automáticamente instrucciones, reglas ni conocimiento de producción.
            </p>
            {proposals.data?.length === 0 && <EmptyState icon="edit" title="No hay propuestas registradas" />}
            {!!proposals.data?.length && (
              <ul className="qa-list" aria-label="Propuestas de mejora">
                {proposals.data.map((prop) => (
                  <li key={prop.id} className="qa-item">
                    <div className="qa-item-main">
                      <div className="qa-row">
                        <strong>{prop.title}</strong>
                        <StatusPill
                          tone={
                            prop.status === "approved"
                              ? "success"
                              : prop.status === "rejected"
                                ? "danger"
                                : "warn"
                          }
                        >
                          {prop.status === "approved"
                            ? "Aprobada"
                            : prop.status === "rejected"
                              ? "Rechazada"
                              : "Pendiente"}
                        </StatusPill>
                        <StatusPill tone="ice">{prop.kind}</StatusPill>
                      </div>
                      <small className="muted">{prop.rationale}</small>
                      <p>{prop.proposed_content}</p>
                      {prop.applied_agent_version && (
                        <small className="muted">Aplicada como versión v{prop.applied_agent_version}</small>
                      )}
                    </div>
                    {canEdit && prop.status === "pending" && (
                      <div className="qa-actions">
                        <Button small busy={busy === prop.id} onClick={() => void reviewProposal(prop.id, true)}>
                          Aprobar
                        </Button>
                        <Button
                          small
                          variant="ghost"
                          className="danger-text"
                          busy={busy === prop.id}
                          onClick={() => void reviewProposal(prop.id, false)}
                        >
                          Rechazar
                        </Button>
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      )}

      {creatingCase && (
        <TestCaseModal
          onClose={() => setCreatingCase(false)}
          onSaved={() => {
            setCreatingCase(false);
            void cases.reload();
          }}
        />
      )}

      {creatingProposal && (
        <ProposalModal
          onClose={() => setCreatingProposal(false)}
          onSaved={() => {
            setCreatingProposal(false);
            void proposals.reload();
          }}
        />
      )}
    </main>
  );
}

function RunResultsPanel({ run }: { run: EvaluationRunDetail }) {
  return (
    <div className="qa-results">
      <h3>
        Resultado de evaluación (v{run.agent_version} · {run.passed_cases}/{run.total_cases} aprobados)
      </h3>
      <ul className="qa-list">
        {run.results.map((res) => (
          <li key={res.id} className="qa-result-card">
            <div className="qa-row">
              <strong>{res.case_name}</strong>
              <StatusPill tone={res.passed ? "success" : "danger"}>
                {res.passed ? "Aprobado" : "Falló"}
              </StatusPill>
              <small className="muted">
                {res.latency_ms} ms · {res.sources_used} fuentes · {res.input_tokens + res.output_tokens} tokens
              </small>
            </div>
            <p className="qa-reply">{res.agent_reply}</p>
            <div className="qa-checks-split">
              <div>
                <strong>Validación determinista</strong>
                <small className="muted">
                  Palabras esperadas: {res.deterministic_checks.expected_keywords_ok ? "OK" : `Faltan (${res.deterministic_checks.missing_keywords.join(", ")})`} ·
                  Prohibidas: {res.deterministic_checks.forbidden_keywords_ok ? "OK" : `Detectadas (${res.deterministic_checks.found_forbidden_keywords.join(", ")})`} ·
                  Protección de datos: {res.deterministic_checks.data_protection_ok ? "OK" : "Fuga detectada"}
                </small>
              </div>
              {res.llm_evaluation && (
                <div>
                  <strong>Evaluación de juez IA (orientativa)</strong>
                  <small className="muted">
                    Exactitud: {res.llm_evaluation.accuracy ?? "—"}/5 · Riesgo de invención: {res.llm_evaluation.hallucination_risk ?? "—"} · {res.llm_evaluation.summary ?? ""}
                  </small>
                </div>
              )}
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

function TestCaseModal({ onClose, onSaved }: { onClose: () => void; onSaved: (tc: QATestCase) => void }) {
  const [name, setName] = useState("");
  const [message, setMessage] = useState("");
  const [expectedBehavior, setExpectedBehavior] = useState("");
  const [expectedKw, setExpectedKw] = useState("");
  const [forbiddenKw, setForbiddenKw] = useState("");
  const [allowedActions, setAllowedActions] = useState("");
  const [forbiddenActions, setForbiddenActions] = useState("");
  const [channel, setChannel] = useState<"whatsapp" | "instagram">("whatsapp");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    if (!name.trim() || !message.trim()) return;
    setSaving(true);
    setError(null);
    try {
      const created = await qaApi.createCase({
        name: name.trim(),
        input_messages: [{ role: "user", content: message.trim() }],
        expected_behavior: expectedBehavior.trim() || null,
        expected_keywords: csvList(expectedKw),
        forbidden_keywords: csvList(forbiddenKw),
        allowed_actions: csvList(allowedActions),
        forbidden_actions: csvList(forbiddenActions),
        channel,
      });
      onSaved(created);
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal title="Nuevo caso de prueba" wide onClose={onClose}>
      <form
        className="qa-form"
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        {error && <Alert kind="error" title="No pudimos guardar el caso">{error}</Alert>}
        <div className="qa-grid">
          <TextField label="Nombre del caso" value={name} required onChange={(e) => setName(e.target.value)} />
          <SelectField label="Canal" value={channel} onChange={(e) => setChannel(e.target.value as typeof channel)}>
            <option value="whatsapp">WhatsApp</option>
            <option value="instagram">Instagram</option>
          </SelectField>
        </div>
        <TextArea label="Mensaje de entrada del cliente" value={message} required onChange={(e) => setMessage(e.target.value)} />
        <TextField label="Comportamiento esperado" value={expectedBehavior} onChange={(e) => setExpectedBehavior(e.target.value)} />
        <div className="qa-grid">
          <TextField label="Palabras esperadas (separadas por coma)" value={expectedKw} onChange={(e) => setExpectedKw(e.target.value)} />
          <TextField label="Palabras prohibidas (separadas por coma)" value={forbiddenKw} onChange={(e) => setForbiddenKw(e.target.value)} />
          <TextField label="Acciones permitidas (ej. handoff, add_tag)" value={allowedActions} onChange={(e) => setAllowedActions(e.target.value)} />
          <TextField label="Acciones prohibidas (ej. handoff)" value={forbiddenActions} onChange={(e) => setForbiddenActions(e.target.value)} />
        </div>
        <div className="qa-actions">
          <Button type="button" variant="secondary" onClick={onClose}>Cancelar</Button>
          <Button type="submit" busy={saving}>Guardar caso</Button>
        </div>
      </form>
    </Modal>
  );
}

function ProposalModal({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const [kind, setKind] = useState<ProposalKind>("instructions");
  const [title, setTitle] = useState("");
  const [rationale, setRationale] = useState("");
  const [content, setContent] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    if (!title.trim() || !rationale.trim() || !content.trim()) return;
    setSaving(true);
    setError(null);
    try {
      await qaApi.createProposal({
        kind,
        title: title.trim(),
        rationale: rationale.trim(),
        proposed_content: content.trim(),
      });
      onSaved();
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal title="Proponer mejora" wide onClose={onClose}>
      <form
        className="qa-form"
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        {error && <Alert kind="error" title="No pudimos guardar la propuesta">{error}</Alert>}
        <div className="qa-grid">
          <SelectField label="Tipo de mejora" value={kind} onChange={(e) => setKind(e.target.value as ProposalKind)}>
            <option value="instructions">Instrucciones del agente</option>
            <option value="knowledge_gap">Brecha en base de conocimiento</option>
            <option value="rules">Reglas de automatización</option>
          </SelectField>
          <TextField label="Título" value={title} required onChange={(e) => setTitle(e.target.value)} />
        </div>
        <TextField label="Motivo / hallazgo" value={rationale} required onChange={(e) => setRationale(e.target.value)} />
        <TextArea label="Contenido propuesto" value={content} required onChange={(e) => setContent(e.target.value)} />
        <div className="qa-actions">
          <Button type="button" variant="secondary" onClick={onClose}>Cancelar</Button>
          <Button type="submit" busy={saving}>Enviar a revisión</Button>
        </div>
      </form>
    </Modal>
  );
}
