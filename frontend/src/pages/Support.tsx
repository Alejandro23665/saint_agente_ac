import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { crmApi } from "../api/crm";
import { inboxApi } from "../api/inbox";
import { pipelinesApi } from "../api/pipelines";
import { teamApi } from "../api/team";
import { active, CATEGORIES, PRIORITIES, STATUSES, supportApi } from "../api/support";
import type { Category, Priority, Suggestion, TicketDetail, TicketFields, TicketStatus } from "../api/support";
import { useAuth, useRole } from "../auth/session";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { EmptyState, Spinner, StatusPill } from "../components/Feedback";
import { SelectField, TextArea, TextField } from "../components/Field";
import { ContextSplit, SalesContextPanel } from "../components/SalesContextPanel";
import { Modal } from "../components/Modal";
import { useToast } from "../components/Toast";
import { dateTime } from "../lib/format";
import { errorText, useResource } from "../lib/useResource";
import "./support.css";

function Options({ labels }: { labels: Record<string, string> }) {
  return <>{Object.entries(labels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</>;
}
const emptyFields: TicketFields = {
  subject: "", description: "", category: "general", priority: "normal",
  owner_user_id: null, conversation_id: null, opportunity_id: null,
};
function Fields({ fields, change, contact, existingOwner }: {
  fields: TicketFields; change: (next: Partial<TicketFields>) => void; contact: string;
  existingOwner?: string | null;
}) {
  const { session } = useAuth();
  const { canEdit } = useRole();
  const members = useResource(teamApi.members);
  const chats = useResource(() => contact ? crmApi.history(contact) : Promise.resolve({ items: [], after: null }), [contact]);
  const opps = useResource(() => contact ? pipelinesApi.opportunities({ contact_id: contact }) : Promise.resolve([]), [contact]);
  const userId = session?.user.id;
  const ownerLocked = !canEdit && Boolean(existingOwner && existingOwner !== userId);
  return <>
    <TextField label="Asunto" required maxLength={200} value={fields.subject} onChange={e => change({ subject: e.target.value })} />
    <TextArea label="Descripción del caso" required maxLength={4096} rows={4} value={fields.description} onChange={e => change({ description: e.target.value })} />
    <div className="support-fields">
      <SelectField label="Categoría" value={fields.category} onChange={e => change({ category: e.target.value as Category })}><Options labels={CATEGORIES} /></SelectField>
      <SelectField label="Prioridad" value={fields.priority} onChange={e => change({ priority: e.target.value as Priority })}><Options labels={PRIORITIES} /></SelectField>
      <SelectField label="Responsable" disabled={ownerLocked || members.loading || !!members.error} value={fields.owner_user_id ?? ""} onChange={e => change({ owner_user_id: e.target.value || null })}>
        <option value="">Sin asignar</option>
        {(members.data ?? []).filter(m => canEdit || m.user_id === userId || m.user_id === existingOwner)
          .map(m => <option key={m.user_id} value={m.user_id}>{m.full_name}</option>)}
        {fields.owner_user_id && !(members.data ?? []).some(m => m.user_id === fields.owner_user_id) &&
          <option value={fields.owner_user_id}>Responsable actual</option>}
      </SelectField>
      <SelectField label="Conversación vinculada" disabled={!contact || chats.loading || !!chats.error} value={fields.conversation_id ?? ""} onChange={e => change({ conversation_id: e.target.value || null })}>
        <option value="">Sin conversación</option>
        {fields.conversation_id && !chats.data?.items.some(c => c.id === fields.conversation_id) &&
          <option value={fields.conversation_id}>Conversación vinculada</option>}
        {chats.data?.items.map(c => <option key={c.id} value={c.id}>{c.status === "open" ? "Abierta" : "Cerrada"} · {dateTime(c.last_message_at || c.created_at)}</option>)}
      </SelectField>
    </div>
    <SelectField label="Oportunidad vinculada (opcional)" disabled={!contact || opps.loading || !!opps.error} value={fields.opportunity_id ?? ""} onChange={e => change({ opportunity_id: e.target.value || null })}>
      <option value="">Sin oportunidad</option>
      {fields.opportunity_id && !opps.data?.some(o => o.id === fields.opportunity_id) &&
        <option value={fields.opportunity_id}>Oportunidad vinculada</option>}
      {opps.data?.map(o => <option key={o.id} value={o.id}>{o.title}</option>)}
    </SelectField>
    {(members.error || chats.error || opps.error) && <Alert kind="warn" title="No cargaron algunas relaciones">Puedes recargar la página para volver a consultarlas.</Alert>}
  </>;
}

function CreateTicket({ contact: initialContact, conversation, close, saved }: {
  contact: string; conversation: string; close: () => void; saved: (id: string) => void;
}) {
  const { session } = useAuth();
  const [contact, setContact] = useState(initialContact);
  const [search, setSearch] = useState("");
  const customers = useResource(() => crmApi.list({ q: search }), [search]);
  const selected = useResource(() => contact ? crmApi.get(contact) : Promise.resolve(null), [contact]);
  const cases = useResource(() => contact ? supportApi.list({ contact_id: contact }) : Promise.resolve({ items: [], next_offset: null }), [contact]);
  const current = cases.data?.items.find(t => t.contact_id === contact && active(t.status));
  const [fields, setFields] = useState<TicketFields>({ ...emptyFields, conversation_id: conversation || null, owner_user_id: session?.user.id ?? null });
  const [requestId] = useState(() => crypto.randomUUID());
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  return <Modal title="Nuevo ticket" wide onClose={close} dismissable={!busy}>
    <form className="stack" onSubmit={async e => {
      e.preventDefault();
      setBusy(true); setError("");
      try { saved((await supportApi.create({ ...fields, contact_id: contact, request_id: requestId })).id); }
      catch (e) { setError(errorText(e)); void cases.reload(); }
      finally { setBusy(false); }
    }}>
      {error && <Alert kind="error" title="No se pudo crear el ticket">{error}</Alert>}
      <TextField label="Buscar cliente" value={search} onChange={e => setSearch(e.target.value)} />
      <SelectField label="Cliente" required value={contact} onChange={e => {
        setContact(e.target.value); setFields(f => ({ ...f, conversation_id: null, opportunity_id: null }));
      }}>
        <option value="">Selecciona un cliente</option>
        {contact && !customers.data?.items.some(c => c.id === contact) && <option value={contact}>{selected.data?.name || selected.data?.phone || "Cliente seleccionado"}</option>}
        {customers.data?.items.map(c => <option key={c.id} value={c.id}>{c.name || c.phone || "Cliente sin nombre"}</option>)}
      </SelectField>
      {customers.error && <Alert kind="error" title="No se pudieron cargar los clientes">{customers.error}</Alert>}
      {current ? <div className="support-subsection">
        <strong>Ya existe un caso activo para este cliente.</strong>
        <Link to={`/soporte/${current.id}`} onClick={close}>{current.subject} · {STATUSES[current.status]}</Link>
      </div> : <>
        <Fields fields={fields} change={next => setFields(f => ({ ...f, ...next }))} contact={contact} />
        {cases.error && <Alert kind="error" title="No se pudieron comprobar los casos existentes">{cases.error}</Alert>}
        <div className="support-actions">
          <Button variant="secondary" onClick={close} disabled={busy}>Cancelar</Button>
          <Button type="submit" busy={busy} disabled={!contact || cases.loading || !!cases.error || selected.loading || !!selected.error || !selected.data}>Crear ticket</Button>
        </div>
      </>}
    </form>
  </Modal>;
}

const EVENT_LABELS: Record<string, string> = {
  created: "Caso creado", updated: "Datos actualizados", note: "Nota interna",
  reply: "Respuesta al cliente", attachment: "Adjunto vinculado", escalated: "Escalado al equipo",
  ai_suggestion: "Asistencia IA solicitada",
};
const CHANGE_LABELS: Record<string, string> = {
  status: "Estado", priority: "Prioridad", category: "Categoría", owner_user_id: "Responsable",
  conversation_id: "Conversación", opportunity_id: "Oportunidad", subject: "Asunto", description: "Descripción",
  reason: "Motivo", requires_human: "Requiere revisión", sources: "Fuentes",
};
function eventValue(key: string, value: unknown, names: Record<string, string>): string {
  if (Array.isArray(value)) return value.map(v => eventValue(key, v, names)).join(key === "sources" ? ", " : " → ");
  if (value == null) return "Sin asignar";
  if (key === "status") return STATUSES[value as TicketStatus] || String(value);
  if (key === "priority") return PRIORITIES[value as Priority] || String(value);
  if (key === "category") return CATEGORIES[value as Category] || String(value);
  if (key === "owner_user_id") return names[String(value)] || "Miembro " + String(value).slice(0, 8);
  if (typeof value === "boolean") return value ? "Sí" : "No";
  return String(value);
}
function TicketHistory({ ticket }: { ticket: TicketDetail }) {
  const members = useResource(teamApi.members);
  const [older, setOlder] = useState<TicketDetail["events"]>([]);
  const [next, setNext] = useState(ticket.events_next_offset);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => { setOlder([]); setNext(ticket.events_next_offset); }, [ticket.updated_at]);
  const names = Object.fromEntries((members.data || []).map(m => [m.user_id, m.full_name]));
  const status: Record<string, string> = { queued: "En cola", sending: "Enviando", sent: "Enviado",
    delivered: "Entregado", read: "Leído", failed: "Falló", received: "Recibido" };
  return <section className="support-subsection">
    <h2>Historial del caso</h2>
    <ol className="support-history">{[...ticket.events, ...older.filter(e => !ticket.events.some(current => current.id === e.id))].map(e => <li key={e.id}>
      <div className="support-line"><strong>{EVENT_LABELS[e.kind] || e.kind}</strong><small>{dateTime(e.created_at)} · {e.actor_name || "Usuario no disponible"}</small></div>
      {e.body && <p className="support-text">{e.body}</p>}
      {Object.entries(e.details).map(([k, v]) => <p className="support-text muted" key={k}>{CHANGE_LABELS[k] || k} · {eventValue(k, v, names)}</p>)}
      {e.kind === "reply" && <span className="muted">{e.message_status ? status[e.message_status] || e.message_status : "Mensaje no disponible"}</span>}
      {e.kind === "attachment" && <span>{e.content_type === "image" ? "Imagen" : "Audio"} · {e.media_available ? "Disponible en conversación" : "Adjunto no disponible o caducado"}</span>}
      {e.conversation_id && (e.kind === "reply" || e.kind === "attachment") && <Link to={`/bandeja/${e.conversation_id}`}>Ver conversación</Link>}
    </li>)}</ol>
    {error && <Alert kind="error" title="No cargaron los eventos anteriores">{error}</Alert>}
    {next != null && <Button variant="secondary" busy={busy} onClick={async () => {
      setBusy(true); setError("");
      try {
        const page = await supportApi.get(ticket.id, next);
        setOlder(old => [...new Map([...old, ...page.events].map(e => [e.id, e])).values()]);
        setNext(page.events_next_offset);
      } catch (e) { setError(errorText(e)); } finally { setBusy(false); }
    }}>Ver eventos anteriores</Button>}
  </section>;
}

function TicketEditor({ ticket, refresh }: { ticket: TicketDetail; refresh: () => Promise<void> }) {
  const toast = useToast();
  const { session } = useAuth();
  const { canEdit } = useRole();
  const [fields, setFields] = useState<TicketFields>(() => ({
    subject: ticket.subject, description: ticket.description, category: ticket.category, priority: ticket.priority,
    owner_user_id: ticket.owner_user_id, conversation_id: ticket.conversation_id, opportunity_id: ticket.opportunity_id,
  }));
  const [status, setStatus] = useState(ticket.status);
  const [version, setVersion] = useState(ticket.updated_at);
  useEffect(() => {
    setFields({ subject: ticket.subject, description: ticket.description, category: ticket.category,
      priority: ticket.priority, owner_user_id: ticket.owner_user_id, conversation_id: ticket.conversation_id,
      opportunity_id: ticket.opportunity_id });
    setStatus(ticket.status); setVersion(ticket.updated_at);
  }, [ticket.updated_at]);
  const [note, setNote] = useState("");
  const [noteKey, setNoteKey] = useState(() => crypto.randomUUID());
  const [reply, setReply] = useState("");
  const [replyKey, setReplyKey] = useState(() => crypto.randomUUID());
  const [attachment, setAttachment] = useState("");
  const [attachKey, setAttachKey] = useState(() => crypto.randomUUID());
  const [reason, setReason] = useState("");
  const [suggestion, setSuggestion] = useState<Suggestion | null>(null);
  const [confirm, setConfirm] = useState<"reply" | "ai" | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const conversation = useResource(() => ticket.conversation_id ? inboxApi.get(ticket.conversation_id) : Promise.resolve(null), [ticket.conversation_id]);
  const messages = useResource(() => ticket.conversation_id ? inboxApi.messages(ticket.conversation_id) : Promise.resolve([]), [ticket.conversation_id]);
  useEffect(() => { setAttachment(""); setAttachKey(crypto.randomUUID()); }, [ticket.conversation_id]);
  const canReply = active(ticket.status) && conversation.data?.id === ticket.conversation_id && conversation.data?.status === "open" && !conversation.data.opted_out_at && !conversation.error;
  async function run(action: () => Promise<unknown>, message: string) {
    setBusy(true); setError("");
    try { await action(); await refresh(); toast.success(message); }
    catch (e) { setError(errorText(e)); }
    finally { setBusy(false); }
  }
  const allowed = active(ticket.status) ? (Object.keys(STATUSES) as TicketStatus[]).filter(s => s !== "closed")
    : ticket.status === "resolved" ? ["resolved", "closed", "in_progress"] as TicketStatus[] : ["closed", "in_progress"] as TicketStatus[];
  return <div className="support-detail">
    {error && <Alert kind="error" title="No se pudo completar la acción">{error} <Button small variant="secondary" onClick={() => void refresh()}>Recargar caso</Button></Alert>}
    <section className="support-subsection">
      <div className="support-line"><h2>Datos y asignación</h2><StatusPill tone={active(ticket.status) ? "ice" : "muted"}>{STATUSES[ticket.status]}</StatusPill></div>
      <form className="stack" onSubmit={e => {
        e.preventDefault();
        const modified = Object.fromEntries(Object.entries(fields).filter(([k, v]) => v !== ticket[k as keyof TicketFields]));
        void run(() => supportApi.patch(ticket.id, { ...modified, status, expected_updated_at: version }), "Caso actualizado");
      }}>
        <Fields fields={fields} change={next => setFields(f => ({ ...f, ...next }))} contact={ticket.contact_id} existingOwner={ticket.owner_user_id} />
        <SelectField label="Estado" value={status} onChange={e => setStatus(e.target.value as TicketStatus)}>
          {allowed.map(s => <option key={s} value={s}>{STATUSES[s]}</option>)}
        </SelectField>
        <div className="support-actions">
          {(!ticket.owner_user_id || canEdit) && ticket.owner_user_id !== session?.user.id && <Button variant="secondary" disabled={busy} onClick={() => setFields(f => ({ ...f, owner_user_id: session?.user.id ?? null }))}>Asignarme</Button>}
          <Button type="submit" busy={busy}>Guardar cambios</Button>
        </div>
      </form>
    </section>
    <section className="support-subsection">
      <h2>Nota interna</h2>
      <form className="stack" onSubmit={e => {
        e.preventDefault(); void run(async () => { await supportApi.note(ticket.id, note, noteKey); setNote(""); setNoteKey(crypto.randomUUID()); }, "Nota privada guardada");
      }}>
        <TextArea label="Nota visible solo para el equipo" value={note} onChange={e => { setNote(e.target.value); setNoteKey(crypto.randomUUID()); }} maxLength={4096} rows={3} required />
        <Button variant="secondary" type="submit" disabled={busy || !note.trim()}>Guardar nota interna</Button>
      </form>
    </section>
    <section className="support-subsection">
      <h2>Respuesta al cliente</h2>
      {conversation.error && <Alert kind="warn" title="No se pudo verificar la conversación">{conversation.error}</Alert>}
      {!canReply && <p className="muted">Para responder, vincula una conversación abierta y verifica que el cliente permite recibir mensajes.</p>}
      <TextArea label="Mensaje al cliente" value={reply} onChange={e => { setReply(e.target.value); setReplyKey(crypto.randomUUID()); }} maxLength={4096} rows={4} disabled={!canReply} />
      <div className="support-actions"><Button disabled={!canReply || !reply.trim() || busy} onClick={() => setConfirm("reply")}>Revisar y enviar</Button></div>
    </section>
    <section className="support-subsection">
      <div className="support-line"><h2>Asistencia de Saint</h2><Button icon="sparkles" variant="secondary" disabled={busy || !active(ticket.status)} onClick={() => setConfirm("ai")}>Analizar caso</Button></div>
      {suggestion && <div className="support-suggestion">
        {suggestion.reason && <Alert kind="warn" title="Revisión del equipo">{suggestion.reason}</Alert>}
        {suggestion.category && <p>Categoría sugerida · {CATEGORIES[suggestion.category]}</p>}
        {suggestion.summary && <p className="support-text">{suggestion.summary}</p>}
        {suggestion.suggested_reply && <><p className="support-text">{suggestion.suggested_reply}</p><Button variant="secondary" disabled={!canReply} onClick={() => {
          setReply(suggestion.suggested_reply!); setReplyKey(crypto.randomUUID()); toast.success("Borrador copiado para revisar");
        }}>Usar como borrador</Button></>}
        {suggestion.sources.length > 0 && <p className="muted">Fuentes consultadas · {suggestion.sources.join(", ")}</p>}
      </div>}
      <form className="stack" onSubmit={e => { e.preventDefault(); void run(async () => { await supportApi.escalate(ticket.id, reason); setReason(""); }, "Caso escalado al equipo"); }}>
        <TextField label="Motivo de escalación" maxLength={200} value={reason} onChange={e => setReason(e.target.value)} disabled={!active(ticket.status)} />
        <Button variant="secondary" disabled={!active(ticket.status) || !reason.trim() || busy} type="submit">Escalar a una persona</Button>
      </form>
    </section>
    <section className="support-subsection">
      <h2>Adjuntos del caso</h2>
      <p className="muted">Vincula imágenes o audios disponibles en la conversación, conservando su caducidad original.</p>
      <SelectField label="Adjunto de la conversación" disabled={!ticket.conversation_id || messages.loading || !!messages.error}
        value={attachment} onChange={e => { setAttachment(e.target.value); setAttachKey(crypto.randomUUID()); }}>
        <option value="">Selecciona un archivo</option>
        {messages.data?.filter(m => m.image_available || m.audio_available).map(m => <option key={m.id} value={m.id}>{m.image_available ? "Imagen" : "Audio"} · {dateTime(m.created_at)}</option>)}
      </SelectField>
      {messages.error && <Alert kind="error" title="No cargaron los adjuntos">{messages.error}</Alert>}
      <Button variant="secondary" disabled={!attachment || busy} onClick={() => void run(async () => { await supportApi.attach(ticket.id, attachment, attachKey); setAttachment(""); setAttachKey(crypto.randomUUID()); }, "Adjunto vinculado")}>Vincular archivo</Button>
    </section>
    {confirm === "reply" && <ConfirmDialog title="Enviar respuesta al cliente" confirmLabel="Enviar mensaje" onClose={() => setConfirm(null)} onConfirm={async () => {
      await supportApi.reply(ticket.id, reply, replyKey); setReply(""); setReplyKey(crypto.randomUUID()); await refresh(); toast.success("Respuesta registrada en la cola de salida");
    }}><p>Revisa el mensaje antes de enviarlo por el canal de la conversación.</p><p className="support-text">{reply}</p></ConfirmDialog>}
    {confirm === "ai" && <ConfirmDialog title="Consultar Saint" confirmLabel="Analizar y sugerir" onClose={() => setConfirm(null)} onConfirm={async () => {
      const proposal = await supportApi.suggest(ticket.id); setSuggestion(proposal); await refresh();
    }}>Se consultará el modelo del negocio con los datos del caso, los mensajes recientes y el conocimiento disponible. Si detecta que el caso requiere revisión, lo escalará al equipo. Cualquier respuesta será un borrador que debes revisar.</ConfirmDialog>}
    <TicketHistory ticket={ticket} />
  </div>;
}

function CasePage({ id }: { id: string }) {
  const resource = useResource(() => supportApi.get(id), [id]);
  const t = resource.data;
  if (resource.loading) return <Spinner label="Cargando caso" />;
  if (resource.error || !t) return <Alert kind="error" title="No se pudo abrir el caso">{resource.error}</Alert>;
  return <>
    <Link className="support-back" to="/soporte">← Soporte</Link>
    <div className="support-line"><div><h1>{t.subject}</h1><Link to={`/clientes/${t.contact_id}`}>{t.contact_name || "Cliente"}</Link></div>
      <Button variant="secondary" onClick={() => void resource.reload()}>Recargar</Button></div>
    {t.conversation_id && <Link to={`/bandeja/${t.conversation_id}`}>Abrir conversación vinculada</Link>}
    {t.opportunity_id && <Link to="/embudos">Consultar embudos</Link>}
    <TicketEditor key={id} ticket={t} refresh={resource.reload} />
  </>;
}

function TicketList() {
  const [params, setParams] = useSearchParams();
  const contact = params.get("cliente") || "";
  const conversation = params.get("conversacion") || "";
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [filters, setFilters] = useState<Record<string, string>>({});
  const [offset, setOffset] = useState(0);
  const members = useResource(teamApi.members);
  const list = useResource(() => supportApi.list({ ...filters, contact_id: contact || undefined, offset }), [contact, filters, offset]);
  const navigate = useNavigate();
  const selected = list.data?.items.find((ticket) => ticket.id === selectedId);
  function filter(key: string, value: string) {
    setFilters(f => ({ ...f, [key]: value })); setOffset(0);
  }
  return <>
    <div className="support-line">
      <div className="page-head">
        <h1>Soporte</h1>
        <p>Casos, escalaciones del agente y seguimiento de atención al cliente.</p>
      </div>
      <Button icon="plus" onClick={() => setCreating(true)}>Nuevo ticket</Button>
    </div>
    {contact && <div className="support-line"><span>Casos del cliente seleccionado</span><Button variant="secondary" small onClick={() => { setParams({}); setOffset(0); }}>Ver todos los clientes</Button></div>}
    <ContextSplit context={selected ? (
      <SalesContextPanel key={selected.id} title={selected.subject} icon="help" focusOnOpen onClose={() => setSelectedId(null)}>
        <dl className="sales-context-facts">
          <div><dt>Cliente</dt><dd>{selected.contact_name || "Cliente"}</dd></div>
          <div><dt>Estado</dt><dd>{STATUSES[selected.status]}</dd></div>
          <div><dt>Prioridad</dt><dd>{PRIORITIES[selected.priority]}</dd></div>
          <div><dt>Responsable</dt><dd>{selected.owner_name || "Sin asignar"}</dd></div>
        </dl>
        <Link className="btn btn-primary" to={`/soporte/${selected.id}`}>Abrir ticket</Link>
      </SalesContextPanel>
    ) : <SalesContextPanel title="Casos de atención" icon="help">
      <p>Selecciona un caso para consultar su estado y responsable.</p>
      <Link className="link-button" to="/bandeja">Abrir conversaciones</Link>
    </SalesContextPanel>}>
    <div className="support-subsection support-ticket-list">
      <div className="support-filters">
        <TextField label="Buscar tickets" value={filters.q || ""} onChange={e => filter("q", e.target.value)} placeholder="Asunto, cliente o teléfono" />
        <SelectField label="Estado" value={filters.status || ""} onChange={e => filter("status", e.target.value)}><option value="">Todos</option><Options labels={STATUSES} /></SelectField>
        <SelectField label="Prioridad" value={filters.priority || ""} onChange={e => filter("priority", e.target.value)}><option value="">Todas</option><Options labels={PRIORITIES} /></SelectField>
        <SelectField label="Categoría" value={filters.category || ""} onChange={e => filter("category", e.target.value)}><option value="">Todas</option><Options labels={CATEGORIES} /></SelectField>
        <SelectField label="Responsable" value={filters.unassigned ? "unassigned" : filters.owner_user_id || ""} onChange={e => {
          setFilters(f => ({ ...f, owner_user_id: e.target.value === "unassigned" ? "" : e.target.value, unassigned: e.target.value === "unassigned" ? "true" : "" })); setOffset(0);
        }}><option value="">Todos</option><option value="unassigned">Sin asignar</option>{members.data?.map(m => <option key={m.user_id} value={m.user_id}>{m.full_name}</option>)}</SelectField>
        <TextField label="Creado desde" type="date" value={filters.date_from || ""} onChange={e => filter("date_from", e.target.value)} />
        <TextField label="Creado hasta" type="date" value={filters.date_to || ""} onChange={e => filter("date_to", e.target.value)} />
      </div>
      <div className="support-actions"><Button small variant="secondary" onClick={() => { setFilters({}); setOffset(0); }}>Limpiar filtros</Button><Button small variant="secondary" onClick={() => void list.reload()}>Actualizar</Button></div>
      {list.loading ? <Spinner label="Cargando tickets" /> : list.error ? <Alert kind="error" title="No se pudieron cargar los tickets">{list.error}</Alert>
        : !list.data?.items.length ? <EmptyState icon="help" title="No hay tickets para estos filtros" /> :
          <ul className="support-list">{list.data.items.map(t => <li key={t.id}><button type="button" aria-expanded={selectedId === t.id} onClick={() => setSelectedId(t.id)} className="support-ticket-row">
            <div><strong>{t.subject}</strong><small>{t.contact_name || "Cliente"} · {CATEGORIES[t.category]}</small></div>
            <div><StatusPill tone={active(t.status) ? "ice" : "muted"}>{STATUSES[t.status]}</StatusPill></div>
            <div>{PRIORITIES[t.priority]}<small>{t.owner_name || "Sin asignar"}</small></div><small>{dateTime(t.updated_at)}</small>
          </button></li>)}</ul>}
      <div className="support-actions"><Button variant="secondary" small disabled={offset === 0} onClick={() => setOffset(o => Math.max(0, o - 50))}>Anterior</Button><Button variant="secondary" small disabled={list.data?.next_offset == null} onClick={() => setOffset(list.data!.next_offset!)}>Siguiente</Button></div>
    </div>
    </ContextSplit>
    {creating && <CreateTicket contact={contact} conversation={conversation} close={() => setCreating(false)} saved={id => { setCreating(false); navigate(`/soporte/${id}`); }} />}
  </>;
}

export function Support() {
  const { id } = useParams();
  return <main className="support-page">{id ? <CasePage key={id} id={id} /> : <TicketList />}</main>;
}
