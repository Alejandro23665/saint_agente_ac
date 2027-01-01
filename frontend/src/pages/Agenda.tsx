import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { agendaApi, APPOINTMENT_STATES } from "../api/agenda";
import type { AgendaConfig, AgendaService, AgendaSettings, AppointmentStatus, Detail, Ranges, ServiceFields } from "../api/agenda";
import { crmApi } from "../api/crm";
import { inboxApi } from "../api/inbox";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { EmptyState, Spinner, StatusPill } from "../components/Feedback";
import { SelectField, Switch, TextArea, TextField } from "../components/Field";
import { ContextSplit, SalesContextPanel } from "../components/SalesContextPanel";
import { Modal } from "../components/Modal";
import { useToast } from "../components/Toast";
import { DAYS } from "../lib/hours";
import { errorText, useResource } from "../lib/useResource";
import "./agenda.css";

export function localDay(value: string | Date, timezone: string) {
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone: timezone, year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(new Date(value));
  const part = (name: string) => parts.find(p => p.type === name)?.value;
  return `${part("year")}-${part("month")}-${part("day")}`;
}
function when(value: string, timezone: string, timeOnly = false) {
  return new Intl.DateTimeFormat("es", { timeZone: timezone, ...(timeOnly ? { hour: "2-digit", minute: "2-digit", hourCycle: "h23" } : { dateStyle: "medium", timeStyle: "short" }) }).format(new Date(value));
}
function statusTone(status: AppointmentStatus) {
  return status === "confirmed" || status === "completed" ? "success" as const : status === "requested" ? "warn" as const : "muted" as const;
}
function Options() {
  return <>{Object.entries(APPOINTMENT_STATES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</>;
}
function Actions({ children }: { children: React.ReactNode }) {
  return <div className="agenda-actions">{children}</div>;
}
function ErrorNotice({ error }: { error: string | null }) {
  return error ? <Alert kind="error" title="No se pudo completar">{error}</Alert> : null;
}

function RangesEditor({ label, ranges, onChange, disabled }: { label: string; ranges: Ranges; onChange: (ranges: Ranges) => void; disabled: boolean }) {
  return <div className="agenda-range">
    <strong>{label}</strong>
    <div className="agenda-range-slots">
      {!ranges.length && <span className="muted">No disponible</span>}
      {ranges.map(([start, end], i) => <div className="agenda-range-pair" key={i}>
        <input className="input" aria-label={`${label}, inicio ${i + 1}`} value={start} disabled={disabled}
          placeholder="09:00" maxLength={5} pattern="[0-9]{2}:[0-9]{2}" required onChange={e => onChange(ranges.map((r, index) => index === i ? [e.target.value, end] : r))} />
        <span>a</span>
        <input className="input" aria-label={`${label}, fin ${i + 1}`} value={end} disabled={disabled}
          placeholder="17:00" maxLength={5} pattern="[0-9]{2}:[0-9]{2}" required onChange={e => onChange(ranges.map((r, index) => index === i ? [start, e.target.value] : r))} />
        {!disabled && <Button small variant="ghost" type="button" aria-label={`Quitar tramo ${i + 1} de ${label}`} onClick={() => onChange(ranges.filter((_, index) => index !== i))}>Quitar</Button>}
      </div>)}
      {!disabled && ranges.length < 3 && <Button small variant="secondary" type="button" onClick={() => onChange([...ranges, ["09:00", "17:00"]])}>Añadir tramo</Button>}
    </div>
  </div>;
}

function Availability({ config, saved }: { config: AgendaSettings; saved: (value: AgendaSettings) => void }) {
  const toast = useToast();
  const [draft, setDraft] = useState<AgendaConfig>(config);
  const [exception, setException] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const readOnly = !config.can_edit;
  const patch = (values: Partial<AgendaConfig>) => setDraft(d => ({ ...d, ...values }));
  return <form className="agenda-panel stack" onSubmit={async e => {
    e.preventDefault(); setBusy(true); setError(null);
    try {
      const { enabled, ai_booking, ai_auto_confirm, days, exceptions, min_notice_minutes, max_days } = draft;
      const updated = await agendaApi.saveSettings({ enabled, ai_booking, ai_auto_confirm, days, exceptions, min_notice_minutes, max_days });
      setDraft(updated); saved(updated); toast.success("Disponibilidad guardada");
    } catch (e) { setError(errorText(e)); } finally { setBusy(false); }
  }}>
    <div><h2>Disponibilidad para citas</h2><p className="muted">Zona del negocio: <strong>{config.timezone}</strong>. Independiente del horario de atención.</p></div>
    {readOnly && <Alert kind="info" title="Solo lectura">La configuración la cambia un administrador o el dueño.</Alert>}
    <ErrorNotice error={error} />
    <Switch label="Aceptar nuevas citas" checked={draft.enabled} disabled={readOnly || busy} onChange={enabled => patch({ enabled })} />
    <Switch label="Permitir reservas desde Saint IA" hint="El cliente debe confirmar con un código de un espacio ofrecido." checked={draft.ai_booking} disabled={readOnly || busy} onChange={ai_booking => patch({ ai_booking })} />
    {draft.ai_booking && <Switch label="Confirmar automáticamente las solicitudes de IA" hint="Si se desactiva, quedan solicitadas y esperan confirmación humana." checked={draft.ai_auto_confirm} disabled={readOnly || busy} onChange={ai_auto_confirm => patch({ ai_auto_confirm })} />}
    <div className="agenda-grid">
      <TextField label="Anticipación mínima (minutos)" type="number" min={0} max={10080} step={1} required disabled={readOnly || busy} value={draft.min_notice_minutes} onChange={e => patch({ min_notice_minutes: Number(e.target.value) })} />
      <TextField label="Ventana de reserva (días)" type="number" min={1} max={365} step={1} required disabled={readOnly || busy} value={draft.max_days} onChange={e => patch({ max_days: Number(e.target.value) })} />
    </div>
    <h3>Horario semanal</h3>
    <p className="muted">Hasta tres tramos por día. Usa HH:MM; 24:00 indica el final del día.</p>
    {DAYS.map(d => <RangesEditor key={d.key} label={d.label} ranges={draft.days[d.key] || []} disabled={readOnly || busy}
      onChange={ranges => patch({ days: { ...draft.days, [d.key]: ranges } })} />)}
    <h3>Excepciones por fecha</h3>
    <p className="muted">Una fecha sin tramos bloquea las reservas de ese día. Una fecha con tramos sustituye el horario semanal.</p>
    {Object.keys(draft.exceptions).sort().map(day => <div className="agenda-exception" key={day}>
      <RangesEditor label={day} ranges={draft.exceptions[day]} disabled={readOnly || busy}
        onChange={ranges => patch({ exceptions: { ...draft.exceptions, [day]: ranges } })} />
      {!readOnly && <Button type="button" small variant="ghost" onClick={() => {
        const next = { ...draft.exceptions }; delete next[day]; patch({ exceptions: next });
      }}>Quitar excepción</Button>}
    </div>)}
    {!readOnly && <div className="agenda-actions">
      <TextField label="Nueva fecha excepcional" type="date" value={exception} onChange={e => setException(e.target.value)} />
      <Button variant="secondary" type="button" disabled={!exception || exception in draft.exceptions || Object.keys(draft.exceptions).length >= 366} onClick={() => {
        patch({ exceptions: { ...draft.exceptions, [exception]: [] } }); setException("");
      }}>Añadir excepción</Button>
    </div>}
    {!readOnly && <Actions><Button type="submit" busy={busy}>Guardar disponibilidad</Button></Actions>}
  </form>;
}

const blankService: ServiceFields = { name: "", description: "", duration_minutes: 30, buffer_minutes: 0, is_active: true };
function ServiceModal({ service, close, saved }: { service?: AgendaService; close: () => void; saved: () => void }) {
  const [fields, change] = useState<ServiceFields>(service || blankService);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const patch = (values: Partial<ServiceFields>) => change(f => ({ ...f, ...values }));
  return <Modal title={service ? "Editar servicio" : "Nuevo servicio"} onClose={close} dismissable={!busy}>
    <form className="stack" onSubmit={async e => {
      e.preventDefault(); setBusy(true); setError(null);
      try {
        const { name, description, duration_minutes, buffer_minutes, is_active } = fields;
        await agendaApi.saveService({ name, description, duration_minutes, buffer_minutes, is_active }, service?.id);
        saved(); close();
      } catch (e) { setError(errorText(e)); } finally { setBusy(false); }
    }}>
      <ErrorNotice error={error} />
      <TextField label="Nombre" required maxLength={120} value={fields.name} onChange={e => patch({ name: e.target.value })} />
      <TextArea label="Descripción" rows={3} maxLength={1000} value={fields.description} onChange={e => patch({ description: e.target.value })} />
      <div className="agenda-grid">
        <TextField label="Duración (minutos)" type="number" min={5} max={480} required value={fields.duration_minutes} onChange={e => patch({ duration_minutes: Number(e.target.value) })} />
        <TextField label="Separación después (minutos)" type="number" min={0} max={180} required value={fields.buffer_minutes} onChange={e => patch({ buffer_minutes: Number(e.target.value) })} />
      </div>
      <Switch label="Servicio activo" checked={fields.is_active} onChange={is_active => patch({ is_active })} />
      <Actions><Button type="button" variant="secondary" onClick={close}>Cancelar</Button><Button type="submit" busy={busy} disabled={!fields.name.trim()}>Guardar servicio</Button></Actions>
    </form>
  </Modal>;
}
function Services({ services, editable, reload }: { services: AgendaService[]; editable: boolean; reload: () => void }) {
  const [editing, setEditing] = useState<AgendaService | "new" | null>(null);
  const [archive, setArchive] = useState<AgendaService | null>(null);
  const toast = useToast();
  return <section className="agenda-panel stack">
    <div className="agenda-line"><div><h2>Servicios reservables</h2><p className="muted">Cada cita ocupa la agenda del negocio durante su duración y separación.</p></div>{editable && <Button icon="plus" onClick={() => setEditing("new")}>Nuevo servicio</Button>}</div>
    {!services.length && <EmptyState icon="calendar" title="Aún no hay servicios">Crea el primer servicio para ofrecer horarios.</EmptyState>}
    {services.map(s => <div className="agenda-service" key={s.id}>
      <div><strong>{s.name}</strong><p>{s.description}</p><small>{s.duration_minutes} min · {s.buffer_minutes} min de separación</small></div>
      <StatusPill tone={s.is_active ? "success" : "muted"}>{s.archived_at ? "Archivado" : s.is_active ? "Activo" : "Inactivo"}</StatusPill>
      {editable && !s.archived_at && <Actions><Button variant="secondary" small onClick={() => setEditing(s)}>Editar</Button><Button variant="ghost" small onClick={() => setArchive(s)}>Archivar</Button></Actions>}
    </div>)}
    {editing && <ServiceModal service={editing === "new" ? undefined : editing} close={() => setEditing(null)} saved={() => { reload(); toast.success("Servicio guardado"); }} />}
    {archive && <ConfirmDialog title="Archivar servicio" confirmLabel="Archivar" danger onClose={() => setArchive(null)} onConfirm={async () => { await agendaApi.archive(archive.id); reload(); toast.success("Servicio archivado"); }}>
      El servicio dejará de aceptar nuevas citas. Las ya registradas se conservan.
    </ConfirmDialog>}
  </section>;
}
function ScheduleModal({ settings, services, contact: initialContact, conversation: initialConversation, appointment, close, saved }: {
  settings: AgendaSettings; services: AgendaService[]; contact: string; conversation: string;
  appointment?: Detail; close: () => void; saved: (detail: Detail) => void;
}) {
  const [contact, setContact] = useState(appointment?.contact_id || initialContact);
  const [search, setSearch] = useState("");
  const [conversation, setConversation] = useState(appointment?.conversation_id || initialConversation);
  const [service, setService] = useState(appointment?.service_id || "");
  const [day, setDay] = useState(appointment ? localDay(appointment.starts_at, settings.timezone) : localDay(new Date(), settings.timezone));
  const [start, setStart] = useState("");
  const [requestId, setRequestId] = useState(() => crypto.randomUUID());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const customers = useResource(() => appointment ? Promise.resolve({ items: [], after: null }) : crmApi.list({ q: search }), [search]);
  const selected = useResource(() => contact && !appointment ? crmApi.get(contact) : Promise.resolve(null), [contact]);
  const chats = useResource(() => contact && !appointment ? crmApi.history(contact) : Promise.resolve({ items: [], after: null }), [contact]);
  const slots = useResource(() => service && day ? agendaApi.slots(service, day, appointment?.id) : Promise.resolve([]), [service, day]);
  const activeServices = services.filter(s => s.is_active && !s.archived_at);
  const reset = () => { setStart(""); setRequestId(crypto.randomUUID()); };
  return <Modal wide title={appointment ? "Reprogramar cita" : "Nueva cita"} onClose={close} dismissable={!busy}>
    <form className="stack" onSubmit={async e => {
      e.preventDefault(); setBusy(true); setError(null);
      try {
        const result = appointment
          ? await agendaApi.reschedule(appointment.id, service, start, appointment.updated_at)
          : await agendaApi.create({ contact_id: contact, conversation_id: conversation || null, service_id: service, starts_at: start, request_id: requestId });
        saved(result); close();
      } catch (e) { setError(errorText(e)); setStart(""); void slots.reload(); } finally { setBusy(false); }
    }}>
      <ErrorNotice error={error} />
      {!appointment && <>
        <TextField label="Buscar cliente" value={search} onChange={e => setSearch(e.target.value)} />
        <SelectField label="Cliente" required value={contact} onChange={e => { setContact(e.target.value); setConversation(""); reset(); }}>
          <option value="">Selecciona un cliente</option>
          {contact && !customers.data?.items.some(c => c.id === contact) && <option value={contact}>{selected.data?.name || selected.data?.phone || "Cliente seleccionado"}</option>}
          {customers.data?.items.map(c => <option key={c.id} value={c.id}>{c.name || c.phone || "Cliente"}</option>)}
        </SelectField>
        <ErrorNotice error={customers.error || selected.error} />
        <SelectField label="Conversación (opcional)" disabled={!contact || chats.loading || !!chats.error} value={conversation} onChange={e => { setConversation(e.target.value); reset(); }}>
          <option value="">Sin conversación</option>
          {conversation && !chats.data?.items.some(c => c.id === conversation) && <option value={conversation}>Conversación seleccionada</option>}
          {chats.data?.items.map(c => <option value={c.id} key={c.id}>{c.status === "open" ? "Abierta" : "Cerrada"} · {when(c.last_message_at || c.created_at, settings.timezone)}</option>)}
        </SelectField>
        <ErrorNotice error={chats.error} />
      </>}
      <SelectField label="Servicio" required value={service} onChange={e => { setService(e.target.value); reset(); }}>
        <option value="">Selecciona un servicio</option>
        {service && !activeServices.some(s => s.id === service) && <option value={service} disabled>Servicio no disponible</option>}
        {activeServices.map(s => <option key={s.id} value={s.id}>{s.name} · {s.duration_minutes} min</option>)}
      </SelectField>
      <TextField label={`Fecha (${settings.timezone})`} type="date" required min={localDay(new Date(), settings.timezone)} value={day} onChange={e => { setDay(e.target.value); reset(); }} />
      {slots.loading && <Spinner label="Consultando espacios" />}
      <ErrorNotice error={slots.error} />
      {service && !slots.loading && !slots.error && <>
        {slots.data?.length ? <div className="agenda-slots" role="group" aria-label="Espacios disponibles">
          {slots.data.map(s => <button type="button" key={s.starts_at} className="agenda-slot" aria-pressed={start === s.starts_at} onClick={() => { setStart(s.starts_at); setRequestId(crypto.randomUUID()); }}>
            {when(s.starts_at, settings.timezone, true)} – {when(s.ends_at, settings.timezone, true)}
          </button>)}
        </div> : <Alert kind="info" title="Sin espacios disponibles">Prueba otra fecha o servicio.</Alert>}
      </>}
      <p className="muted">{appointment ? "Se conservará el estado actual de la cita." : "La cita del asesor se confirma al guardarla."} Saint no enviará avisos automáticos.</p>
      <Actions><Button variant="secondary" type="button" onClick={close}>Cancelar</Button>
        <Button type="submit" busy={busy} disabled={!settings.enabled || !contact || !service || !start || slots.loading || !!slots.error || (!appointment && (selected.loading || selected.data?.id !== contact || !!selected.error))}>{appointment ? "Guardar cambio" : "Confirmar cita"}</Button></Actions>
    </form>
  </Modal>;
}

function DetailPanel({ id, settings, services, close, changed }: { id: string; settings: AgendaSettings; services: AgendaService[]; close: () => void; changed: () => void }) {
  const detail = useResource(() => agendaApi.get(id), [id]);
  const [rescheduling, setRescheduling] = useState(false);
  const [confirm, setConfirm] = useState<AppointmentStatus | null>(null);
  const toast = useToast();
  const a = detail.data;
  const thread = useResource(() => a?.conversation_id ? inboxApi.get(a.conversation_id) : Promise.resolve(null), [a?.conversation_id]);
  if (rescheduling && a) return <ScheduleModal settings={settings} services={services} contact="" conversation="" appointment={a} close={() => setRescheduling(false)} saved={updated => { detail.setData(updated); changed(); toast.success("Cita reprogramada"); }} />;
  const next: AppointmentStatus[] = a?.status === "requested" ? ["confirmed", "cancelled"] : a?.status === "confirmed" ? ["completed", "no_show", "cancelled"] : [];
  if (confirm && a) return <ConfirmDialog title="Actualizar cita" confirmLabel="Confirmar cambio" danger={confirm === "cancelled"} onClose={() => setConfirm(null)} onConfirm={async () => {
      const updated = await agendaApi.status(a.id, confirm, a.updated_at); detail.setData(updated); changed(); toast.success("Cita actualizada");
    }}>El estado cambiará a «{APPOINTMENT_STATES[confirm]}». No se enviarán mensajes automáticamente.</ConfirmDialog>;
  return <>
    <SalesContextPanel title={a?.service_name ?? "Detalle de cita"} icon="calendar" onClose={close} focusOnOpen>
      {detail.loading && <Spinner label="Cargando cita" />}
      <ErrorNotice error={detail.error} />
      {a && <div className="stack">
        <StatusPill tone={statusTone(a.status)}>{APPOINTMENT_STATES[a.status]}</StatusPill>
        <p><strong>{when(a.starts_at, a.timezone)}</strong> – {when(a.ends_at, a.timezone, true)} · {a.timezone}</p>
        <Link to={`/clientes/${a.contact_id}`}>{a.contact_name}</Link>
        {a.conversation_id && thread.data?.id === a.conversation_id && <Link to={`/${thread.data.status === "closed" ? "historial" : "bandeja"}/${a.conversation_id}`}>Abrir conversación vinculada</Link>}
        {a.conversation_id && thread.error && <p className="muted">No se pudo cargar la conversación vinculada. Abre la ficha del cliente.</p>}
        <p className="muted">Origen: {a.source === "ai" ? "Saint IA" : "Asesor"}</p>
        <Actions>
          {(a.status === "requested" || a.status === "confirmed") && <Button variant="secondary" disabled={!settings.enabled} onClick={() => setRescheduling(true)}>Reprogramar</Button>}
          {next.map(state => <Button key={state} variant={state === "cancelled" ? "danger" : "secondary"} disabled={(state === "confirmed" && new Date(a.starts_at) <= new Date()) || ((state === "completed" || state === "no_show") && new Date(a.starts_at) > new Date())}
            onClick={() => setConfirm(state)}>{state === "confirmed" ? "Confirmar solicitud" : state === "cancelled" ? "Cancelar cita" : state === "completed" ? "Marcar completada" : "Marcar no asistió"}</Button>)}
        </Actions>
        <h3>Historial</h3>
        <ul className="agenda-history">{a.events.map(e => <li key={e.id}><strong>{e.kind === "created" ? "Cita creada" : e.kind === "rescheduled" ? "Cita reprogramada" : "Estado actualizado"}</strong><small>{when(e.created_at, a.timezone)} · {e.actor_user_id ? "Equipo" : "Saint IA"}</small>
          {e.kind === "status_changed" && <span>{APPOINTMENT_STATES[e.details.before as AppointmentStatus]} → {APPOINTMENT_STATES[e.details.after as AppointmentStatus]}</span>}
          {e.kind === "rescheduled" && <span>{when(String((e.details.before as Record<string, unknown>).starts_at), String((e.details.before as Record<string, unknown>).timezone))} → {when(String((e.details.after as Record<string, unknown>).starts_at), String((e.details.after as Record<string, unknown>).timezone))}</span>}
        </li>)}</ul>
      </div>}
    </SalesContextPanel>

  </>;
}

export function Agenda() {
  const [params, setParams] = useSearchParams();
  const contact = params.get("cliente") || "";
  const conversation = params.get("conversacion") || "";
  const [tab, setTab] = useState<"appointments" | "services" | "availability">("appointments");
  const [period, setPeriod] = useState("upcoming");
  const [status, setStatus] = useState("");
  const [service, setService] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [offset, setOffset] = useState(0);
  const [creating, setCreating] = useState(false);
  const [selected, setSelected] = useState("");
  const settings = useResource(agendaApi.settings);
  const services = useResource(agendaApi.services);
  const list = useResource(() => agendaApi.list({ period, status: status || undefined, service_id: service || undefined,
    date_from: from || undefined, date_to: to || undefined, contact_id: contact || undefined,
    conversation_id: conversation || undefined, offset }), [period, status, service, from, to, contact, conversation, offset]);
  const toast = useToast();
  const reset = (fn: () => void) => { fn(); setOffset(0); };
  const config = settings.data;
  const reloadServices = () => { void services.reload(); void settings.reload(); };
  return <main className="agenda-page">
    <header className="agenda-line"><div><h1>Agenda</h1><p className="muted">Gestiona las citas, servicios y disponibilidad de tu negocio.</p></div>
      {tab === "appointments" && <Button icon="plus" disabled={!config?.enabled || !services.data?.some(s => s.is_active && !s.archived_at)} onClick={() => setCreating(true)}>Nueva cita</Button>}</header>
    <div className="segmented agenda-tabs" role="group" aria-label="Secciones de agenda">
      {([["appointments", "Citas"], ["services", "Servicios"], ["availability", "Disponibilidad"]] as const).map(([key, label]) => <button type="button" key={key} aria-pressed={tab === key} onClick={() => setTab(key)}>{label}</button>)}
    </div>
    {(settings.loading || services.loading) && <Spinner label="Cargando agenda" />}
    <ErrorNotice error={settings.error || services.error} />
    {config && !config.enabled && <Alert kind="info" title="Agenda sin disponibilidad habilitada">Configura y activa la disponibilidad para reservar. Las citas existentes se mantienen.</Alert>}
    {tab === "availability" && config && <Availability config={config} saved={settings.setData} />}
    {tab === "services" && config && services.data && <Services services={services.data} editable={config.can_edit} reload={reloadServices} />}
    {tab === "appointments" && <ContextSplit context={selected && config && services.data
      ? <DetailPanel key={selected} id={selected} settings={config} services={services.data} close={() => setSelected("")} changed={() => void list.reload()} />
      : config && <SalesContextPanel title={config.enabled ? "Agenda de tu negocio" : "Habilita las reservas"} icon="calendar">
        <p>{config.enabled ? "Selecciona una cita para consultar su horario, cliente e historial." : "Activa un horario disponible para que tu equipo pueda reservar citas."}</p>
        {config.can_edit && <Button variant="secondary" onClick={() => setTab("availability")}>Configurar disponibilidad</Button>}
      </SalesContextPanel>}>
      <section className="agenda-panel stack">
      {(contact || conversation) && <div className="agenda-line"><strong>Mostrando citas vinculadas al cliente{conversation ? " y conversación" : ""}</strong><Button variant="ghost" small onClick={() => reset(() => setParams({}))}>Ver todas</Button></div>}
      <div className="agenda-grid">
        <SelectField label="Periodo" value={period} onChange={e => reset(() => setPeriod(e.target.value))}><option value="upcoming">Próximas</option><option value="past">Pasadas</option><option value="all">Todas</option></SelectField>
        <SelectField label="Estado" value={status} onChange={e => reset(() => setStatus(e.target.value))}><option value="">Todos</option><Options /></SelectField>
        <SelectField label="Servicio" value={service} onChange={e => reset(() => setService(e.target.value))}><option value="">Todos</option>{services.data?.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</SelectField>
        <TextField label="Desde" type="date" value={from} onChange={e => reset(() => setFrom(e.target.value))} />
        <TextField label="Hasta" type="date" value={to} onChange={e => reset(() => setTo(e.target.value))} />
      </div>
      <Actions><Button variant="secondary" small onClick={() => void list.reload()}>Actualizar</Button></Actions>
      {list.loading && <Spinner label="Cargando citas" />}
      <ErrorNotice error={list.error} />
      {!list.loading && !list.error && !list.data?.items.length && <EmptyState icon="calendar" title="No hay citas en este periodo">Las citas aparecerán aquí al reservar un espacio.</EmptyState>}
      {list.data?.items.map(a => <button key={a.id} type="button" className="agenda-appointment" aria-expanded={selected === a.id} onClick={() => setSelected(a.id)}>
        <span><strong>{a.service_name}</strong><small>{a.contact_name}</small></span>
        <span>{when(a.starts_at, a.timezone)}<small>{a.timezone}</small></span>
        <StatusPill tone={statusTone(a.status)}>{APPOINTMENT_STATES[a.status]}</StatusPill>
        <span className="agenda-chevron" aria-hidden="true">›</span>
      </button>)}
      <Actions><Button variant="secondary" small disabled={!offset || list.loading} onClick={() => setOffset(Math.max(0, offset - 50))}>Anterior</Button><Button variant="secondary" small disabled={list.data?.next_offset == null || list.loading} onClick={() => setOffset(list.data!.next_offset!)}>Siguiente</Button></Actions>
      </section>
    </ContextSplit>}
    {creating && config && services.data && <ScheduleModal settings={config} services={services.data} contact={contact} conversation={conversation} close={() => setCreating(false)} saved={a => { void list.reload(); setSelected(a.id); toast.success(a.status === "confirmed" ? "Cita confirmada" : "Cita registrada"); }} />}
  </main>;
}
