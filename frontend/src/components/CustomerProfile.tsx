import { useState } from "react";
import { Link } from "react-router-dom";

import { crmApi, CRM_ORIGIN, SALES_STATUS } from "../api/crm";
import type { ActivityKind, Customer, CustomValue } from "../api/crm";
import { OPPORTUNITY_STATUS_LABELS, pipelinesApi } from "../api/pipelines";
import { useDashboard } from "../layout/dashboard";
import { dateTime, phone } from "../lib/format";
import { errorText, useResource } from "../lib/useResource";
import { Alert } from "./Alert";
import { Button } from "./Button";
import { CustomerForm } from "./CustomerForm";
import { Spinner, StatusPill } from "./Feedback";
import { TextArea, TextField } from "./Field";
import { Icon } from "./Icon";
import { OpportunityCreateModal } from "./OpportunityModal";
import "../pages/customers.css";

const CONSENT = {
  unknown: "Sin registro", granted: "Autorizadas", withdrawn: "Baja registrada",
};

function display(value: CustomValue | undefined): string {
  if (typeof value === "boolean") return value ? "Sí" : "No";
  return value == null || value === "" ? "—" : String(value);
}

function CustomerFacts({ customer }: { customer: Customer }) {
  const fields = useResource(crmApi.fields);
  const { members } = useDashboard();
  const owner = members?.find((member) => member.user_id === customer.owner_user_id);
  const activeFields = fields.data?.filter((field) => field.is_active) ?? [];
  return (
    <div className="crm-facts">
      <dl className="crm-facts-grid">
        <div><dt>Teléfono</dt><dd>{phone(customer.phone) || "—"}</dd></div>
        <div><dt>Correo</dt><dd>{customer.email || "—"}</dd></div>
        <div><dt>Ubicación</dt><dd>{customer.location || "—"}</dd></div>
        <div><dt>Responsable</dt><dd>{owner?.full_name ?? "Sin responsable"}</dd></div>
        <div><dt>{customer.last_seen_at ? "Primer contacto" : "Ficha creada"}</dt><dd>{dateTime(customer.first_seen_at)}</dd></div>
        <div><dt>Último contacto</dt><dd>{customer.last_seen_at ? dateTime(customer.last_seen_at) : "Sin contacto"}</dd></div>
      </dl>
      <section className="crm-section">
        <h3>Comunicaciones</h3>
        <dl className="crm-facts-grid">
          <div><dt>Consentimiento</dt><dd>{CONSENT[customer.consent]}</dd></div>
          <div><dt>Canal preferido</dt><dd>{customer.preferred_channel ? CRM_ORIGIN[customer.preferred_channel] : "—"}</dd></div>
        </dl>
        {customer.consent_at && <small className="muted">
          {dateTime(customer.consent_at)}{customer.consent_evidence ? ` · ${customer.consent_evidence}` : ""}
        </small>}
        {customer.ai_context_allowed && <small className="muted">Primer nombre y empresa disponibles para el agente.</small>}
      </section>
      {fields.error && <Alert kind="error" title="No pudimos cargar los campos personalizados">{fields.error}</Alert>}
      {activeFields.length > 0 && (
        <section className="crm-section">
          <h3>Campos personalizados</h3>
          <dl className="crm-facts-grid">
            {activeFields.map((field) => <div key={field.id}><dt>{field.name}</dt><dd>{display(customer.values[field.id])}</dd></div>)}
          </dl>
        </section>
      )}
      {customer.duplicates.length > 0 && (
        <section className="crm-section">
          <h3>Posibles duplicados</h3>
          <ul className="crm-rows">
            {customer.duplicates.map(({ customer: other, matches }) => (
              <li key={other.id}>
                <Link to={`/clientes/${other.id}`}>{other.name || other.phone || other.email || "Sin nombre"}</Link>
                <small className="muted">{CRM_ORIGIN[other.origin]} · Coincide en {matches.map((match) => match === "email" ? "correo" : "teléfono").join(" y ")}</small>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function CustomerActivity({ id, kind }: { id: string; kind: ActivityKind }) {
  const [pending, setPending] = useState(false);
  const [body, setBody] = useState("");
  const [due, setDue] = useState("");
  const [saving, setSaving] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [more, setMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const resource = useResource(() => crmApi.activities(id, { kind, pending }), [id, kind, pending]);
  const { members } = useDashboard();
  const task = kind === "task";

  async function add() {
    if (!body.trim()) return;
    setSaving(true);
    setError(null);
    try {
      await crmApi.addActivity(id, kind, body.trim(), task ? due : null);
      setBody("");
      setDue("");
      await resource.reload();
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setSaving(false);
    }
  }

  async function toggle(taskId: string, completed: boolean) {
    setBusy(taskId);
    setError(null);
    try {
      const updated = await crmApi.toggleTask(id, taskId, completed);
      resource.setData((value) => value && {
        ...value, items: pending && completed ? value.items.filter((row) => row.id !== taskId)
          : value.items.map((row) => row.id === taskId ? updated : row),
      });
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setBusy(null);
    }
  }

  async function loadMore() {
    if (!resource.data?.after) return;
    setMore(true);
    setError(null);
    try {
      const next = await crmApi.activities(id, { kind, pending, after: resource.data.after });
      resource.setData((current) => current && { after: next.after, items: [...current.items, ...next.items] });
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setMore(false);
    }
  }

  return (
    <section className="crm-section" aria-label={task ? "Tareas del cliente" : "Notas internas"}>
      {error && <Alert kind="error" title="No pudimos guardar o cargar la actividad">{error}</Alert>}
      <form className="crm-activity-form" onSubmit={(event) => { event.preventDefault(); void add(); }}>
        <TextArea label={task ? "Nueva tarea" : "Nueva nota interna"} value={body}
          required maxLength={2000} onChange={(e) => setBody(e.target.value)} />
        {task && <TextField label="Vencimiento" type="date" value={due}
          required onChange={(e) => setDue(e.target.value)} />}
        <Button small type="submit" busy={saving}>{task ? "Crear tarea" : "Guardar nota"}</Button>
      </form>
      {task && <label className="check">
        <input type="checkbox" checked={pending} disabled={more} onChange={(e) => setPending(e.target.checked)} />
        Solo tareas pendientes
      </label>}
      {resource.loading && <Spinner label="Cargando actividad" />}
      {resource.error && <Alert kind="error" title="No pudimos cargar la actividad">{resource.error}</Alert>}
      {resource.data?.items.length === 0 && <p className="muted">{task ? "No hay tareas en esta vista." : "Aún no hay notas internas."}</p>}
      <ul className="crm-rows">
        {resource.data?.items.map((row) => {
          const author = members?.find((member) => member.user_id === row.created_by);
          const today = new Date().toISOString().slice(0, 10);
          const overdue = Boolean(row.due_on && !row.completed_at && row.due_on < today);
          return <li key={row.id}>
            <p className="crm-activity-body">{row.body}</p>
            <small className="muted">
              {dateTime(row.created_at)}{author ? ` · ${author.full_name}` : ""}
            </small>
            {row.due_on && <div className="crm-task-meta">
              <StatusPill tone={row.completed_at ? "success" : overdue ? "danger" : "warn"}>
                {row.completed_at ? "Completada" : overdue ? "Vencida" : "Pendiente"}
              </StatusPill>
              <small>Vence el <time dateTime={row.due_on}>{row.due_on.split("-").reverse().join("/")}</time></small>
              <Button small variant="secondary" busy={busy === row.id} disabled={busy !== null}
                onClick={() => void toggle(row.id, !row.completed_at)}>{row.completed_at ? "Reabrir" : "Completar"}</Button>
            </div>}
          </li>;
        })}
      </ul>
      {resource.data?.after && <Button small variant="secondary" busy={more} onClick={() => void loadMore()}>Ver anteriores</Button>}
    </section>
  );
}

function CustomerHistory({ id }: { id: string }) {
  const resource = useResource(() => crmApi.history(id), [id]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function more() {
    if (!resource.data?.after) return;
    setLoading(true);
    setError(null);
    try {
      const next = await crmApi.history(id, resource.data.after);
      resource.setData((current) => current && { after: next.after, items: [...current.items, ...next.items] });
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setLoading(false);
    }
  }
  return (
    <section className="crm-section" aria-label="Historial de conversaciones">
      {resource.loading && <Spinner label="Cargando conversaciones" />}
      {(resource.error || error) && <Alert kind="error" title="No pudimos cargar el historial">{resource.error || error}</Alert>}
      {resource.data?.items.length === 0 && <p className="muted">Esta ficha aún no tiene conversaciones con Saint.</p>}
      <ul className="crm-rows">
        {resource.data?.items.map((item) => (
          <li key={item.id}>
            <Link to={item.status === "open" ? `/bandeja/${item.id}` : `/historial/${item.id}`}>
              Conversación del {dateTime(item.created_at)} <Icon name="chevronRight" size={14} />
            </Link>
            <small className="muted">{item.status === "open" ? "Abierta" : "Cerrada"}
              {item.last_message_at ? ` · Último mensaje ${dateTime(item.last_message_at)}` : ""}</small>
          </li>
        ))}
      </ul>
      {resource.data?.after && <Button small variant="secondary" busy={loading} onClick={() => void more()}>Ver anteriores</Button>}
    </section>
  );
}

function CustomerOpportunities({ contactId }: { contactId: string }) {
  const opps = useResource(() => pipelinesApi.opportunities({ contact_id: contactId }), [contactId]);
  const [creating, setCreating] = useState(false);
  return (
    <section className="crm-section" aria-label="Oportunidades del cliente">
      <div className="crm-form-actions">
        <Button small icon="plus" onClick={() => setCreating(true)}>Nueva oportunidad</Button>
      </div>
      {opps.loading && <Spinner label="Cargando oportunidades" />}
      {opps.error && <Alert kind="error" title="No pudimos cargar las oportunidades">{opps.error}</Alert>}
      {opps.data?.length === 0 && <p className="muted">Esta ficha aún no tiene oportunidades registradas.</p>}
      <ul className="crm-rows">
        {opps.data?.map((opp) => (
          <li key={opp.id}>
            <div className="crm-task-meta">
              <Link to="/embudos"><strong>{opp.title}</strong></Link>
              <StatusPill tone={opp.status === "won" ? "success" : opp.status === "lost" ? "danger" : "ice"}>
                {OPPORTUNITY_STATUS_LABELS[opp.status]}
              </StatusPill>
            </div>
            <small className="muted">
              {opp.estimated_value != null ? `${opp.currency} ${opp.estimated_value}` : "Sin valor estimado"}
              {opp.interest_item ? ` · ${opp.interest_item}` : ""}
            </small>
          </li>
        ))}
      </ul>
      {creating && (
        <OpportunityCreateModal
          contactId={contactId}
          onClose={() => setCreating(false)}
          onSaved={() => {
            setCreating(false);
            void opps.reload();
          }}
        />
      )}
    </section>
  );
}

const TABS = {
  profile: "Ficha",
  opportunities: "Oportunidades",
  notes: "Notas",
  tasks: "Tareas",
  history: "Historial",
} as const;

export function CustomerProfile({ id, onSaved }: { id: string; onSaved?: () => void }) {
  const profile = useResource(() => crmApi.get(id), [id]);
  const [tab, setTab] = useState<keyof typeof TABS>("profile");
  const [editing, setEditing] = useState(false);
  if (profile.loading) return <Spinner label="Cargando ficha del cliente" />;
  if (profile.error || !profile.data) return <Alert kind="error" title="No pudimos abrir la ficha">{profile.error}</Alert>;
  const customer = profile.data;
  if (editing) return <CustomerForm customer={customer} cancel={() => setEditing(false)} saved={(updated) => {
    profile.setData(updated);
    setEditing(false);
    onSaved?.();
  }} />;
  return (
    <div className="crm-profile">
      <header className="crm-profile-head">
        <div>
          <h2>{customer.name || customer.phone || "Cliente sin nombre"}</h2>
          <p className="muted">{[customer.company, CRM_ORIGIN[customer.origin]].filter(Boolean).join(" · ")}</p>
        </div>
        <div className="row">
          <Link className="btn btn-secondary btn-small" to={`/soporte?cliente=${id}`}>Casos de soporte</Link>
          <Link className="btn btn-secondary btn-small" to={`/agenda?cliente=${id}`}>Citas</Link>
          <Button variant="secondary" small icon="edit" onClick={() => setEditing(true)}>Editar ficha</Button>
        </div>
      </header>
      <div className="crm-badges">
        <StatusPill tone="ice">{SALES_STATUS[customer.status]}</StatusPill>
        {customer.tags.map((tag) => <StatusPill key={tag.id} tone="muted">{tag.name}</StatusPill>)}
      </div>
      <div className="segmented crm-tabs" role="group" aria-label="Secciones de la ficha">
        {(Object.keys(TABS) as (keyof typeof TABS)[]).map((key) => (
          <button key={key} type="button" aria-pressed={tab === key} onClick={() => setTab(key)}>{TABS[key]}</button>
        ))}
      </div>
      {tab === "profile" && <CustomerFacts customer={customer} />}
      {tab === "opportunities" && <CustomerOpportunities contactId={id} />}
      {(tab === "notes" || tab === "tasks") && <CustomerActivity key={tab} id={id} kind={tab === "notes" ? "note" : "task"} />}
      {tab === "history" && <CustomerHistory id={id} />}
    </div>
  );
}
