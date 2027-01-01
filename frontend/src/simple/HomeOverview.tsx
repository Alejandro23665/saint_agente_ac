import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, ArrowUpRight, CalendarClock, ChevronRight, MessagesSquare, Package, Search, Sparkles } from "lucide-react";
import { commerceApi } from "../api/commerce";
import { followupsApi } from "../api/followups";
import { usageApi } from "../api/usage";
import type { Conversation, UsageReport } from "../api/types";
import { Horizon, type DayPart } from "../components/Horizon";
import { useDashboard, useDashboardRefresh } from "../layout/dashboard";
import { contactName, previewText } from "../lib/inbox";
import { timeAgo } from "../lib/format";
import type { InboxList } from "../lib/useInboxList";
import { useResource } from "../lib/useResource";

interface Props {
  name: string;
  business: string;
  find: () => void;
  chats: Conversation[];
  recent: InboxList;
  canEdit: boolean;
  botAllowed: boolean;
  setup?: { label: string; sub: string; to: string };
}

const waitingUrl = "/bandeja?waiting=1";
const ordersUrl = "/pedidos?estado=pending";
const jobsUrl = "/seguimientos?estado=scheduled";

export function businessTime(date: Date, zone?: string) {
  let timeZone: string;
  try {
    timeZone = new Intl.DateTimeFormat("es", { timeZone: zone }).resolvedOptions().timeZone;
  } catch {
    timeZone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  }
  const hour = Number(date.toLocaleTimeString("en-GB", { timeZone, hour: "2-digit", hourCycle: "h23" }));
  const period: DayPart = hour < 5 || hour >= 19 ? "night" : hour < 12 ? "morning" : "afternoon";
  return { period, timeZone, day: date.toLocaleDateString("sv-SE", { timeZone }) };
}

function Activity({ report }: { report: UsageReport }) {
  const [metric, setMetric] = useState<"ai_replies" | "inbound_messages">("ai_replies");
  const days = report.days;
  const values = days.map(d => d[metric]);
  const max = Math.max(1, ...values);
  const replies = metric === "ai_replies";
  return <section className="ab-card">
    <div className="ab-title"><h2>Últimos 7 días</h2>
      <button className="link-button" onClick={() => setMetric(replies ? "inbound_messages" : "ai_replies")}>
        {replies ? "Ver mensajes" : "Ver respuestas"}
      </button>
    </div>
    <p className="ab-total"><strong>{values.reduce((a,b) => a+b, 0).toLocaleString("es-VE")}</strong> {replies ? "respuestas de IA" : "mensajes recibidos"}</p>
    <ul className="ab-bars" aria-label="Actividad por día">{days.map((d,i) => {
      const date = new Date(d.day + "T12:00:00Z");
      const day = date.toLocaleDateString("es", { weekday:"short", timeZone:"UTC" });
      const missing = !report.tracking_since || d.day < report.tracking_since;
      return <li key={d.day} title={d.day + " · " + (missing ? "Sin registro" : values[i])}>
        <span>{missing ? "—" : values[i]}</span>
        <i style={{ height: Math.max(2, 70 * values[i] / max) }} />
        <span>{day}</span>
      </li>;
    })}</ul>
    <Link className="ab-detail" to="/consumo">Ver consumo <ArrowRight size={15}/></Link>
  </section>;
}

export function HomeOverview({ name, business, find, chats, recent, canEdit, botAllowed, setup }: Props) {
  const { tenant, hours, counts, failed } = useDashboard();
  const refresh = useDashboardRefresh();
  const [now, setNow] = useState(() => new Date());
  const { period, timeZone, day } = businessTime(now, tenant?.timezone || hours?.timezone);
  const orders = useResource(() => commerceApi.listOrders({ status:"pending" }));
  const jobs = useResource(() => followupsApi.listJobs({ status:"scheduled", limit:1 }));
  const usage = useResource(() => canEdit ? usageApi.get("last_7_days") : Promise.resolve(null), [canEdit, day]);
  const reloadOrders = orders.reload;
  const reloadJobs = jobs.reload;
  const reloadUsage = usage.reload;
  useEffect(() => {
    const update = () => {
      if (document.hidden) return;
      setNow(new Date());
      void reloadOrders();
      void reloadJobs();
      if (canEdit) void reloadUsage();
    };
    const timer = window.setInterval(update, 120000);
    document.addEventListener("visibilitychange", update);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", update);
    };
  }, [canEdit, reloadJobs, reloadOrders, reloadUsage]);

  const pending = !orders.error && Array.isArray(orders.data) ? orders.data : [];
  const firstOrder = pending[0];
  const next = !jobs.error && jobs.data?.[0];
  const jobTime = next ? new Date(next.scheduled_for) : null;
  const jobLabel = jobTime?.toLocaleTimeString("es-VE", { timeZone, hour:"2-digit", minute:"2-digit" });
  const jobDate = jobTime?.toLocaleDateString("es-VE", { timeZone, day:"numeric", month:"short" });
  const report = canEdit && !usage.error && Array.isArray(usage.data?.days) ? usage.data : null;
  const today = report?.days.find(d => d.day === day);
  const waiting = chats.filter(c => c.waiting_reply);
  const chat = !recent.error && waiting[0];
  const greeting = { morning:"Buenos días", afternoon:"Buenas tardes", night:"Buenas noches" }[period];
  const heading = tenant?.timezone ? greeting : "Hola";
  const summary = today && report?.tracking_since && report.tracking_since <= day
    ? "Hoy recibiste " + today.inbound_messages + (today.inbound_messages === 1 ? " mensaje" : " mensajes") +
      " y Saint generó " + today.ai_replies + (today.ai_replies === 1 ? " respuesta." : " respuestas.")
    : counts ? (counts.open === 1 ? "Hay un chat abierto." : "Hay " + counts.open + " chats abiertos.") : "Resumen de tu negocio";
  const orderLink = (id: string) => ordersUrl + "&pedido=" + encodeURIComponent(id);
  const suggestion = () => {
    if (chat) return { label:"Responder a " + contactName(chat), sub:previewText(chat), to:"/bandeja/" + chat.id + "?waiting=1" };
    if (counts?.waiting) return { label:"Abrir chats pendientes", sub:"Hay clientes esperando una respuesta.", to:waitingUrl };
    if (firstOrder) return { label:"Revisar pedido " + firstOrder.order_number, sub:firstOrder.contact_name, to:orderLink(firstOrder.id) };
    if (!botAllowed) return { label:"Revisar estado", sub:"Las respuestas automáticas están en pausa.", to:canEdit ? "/consumo" : "/cuenta" };
    if (setup && !recent.loading && !orders.loading) return setup;
    if (next) return { label:"Ver seguimiento", sub:next.contact_name + " · " + jobDate + " · " + jobLabel, to:jobsUrl };
    return null;
  };
  const action = suggestion();
  const loading = orders.loading || jobs.loading || recent.loading;
  const unavailable = orders.error || jobs.error || recent.error || (!counts && failed);
  const confirmed = pending.filter(o => o.payment_confirmed).length;
  const queue = [
    ...waiting.map(c => ({ id:"c"+c.id, title:contactName(c), sub:previewText(c), to:"/bandeja/" + c.id + "?waiting=1", meta:c.last_message_at && timeAgo(c.last_message_at), icon:MessagesSquare, kind:"chat" })),
    ...pending.slice(0,3).map(o => ({ id:"o"+o.id, title:o.contact_name, sub:o.order_number + (o.payment_confirmed ? " · Pago verificado" : " · Pago sin confirmar"), to:orderLink(o.id), meta:o.currency + " " + o.total, icon:Package, kind:"order" })),
    ...(next ? [{ id:"j"+next.id, title:next.contact_name, sub:"Seguimiento · " + jobDate, to:jobsUrl, meta:jobLabel, icon:CalendarClock, kind:"job" }] : []),
  ];

  return <>
    <header className="today-head">
      <time dateTime={day}>{now.toLocaleDateString("es-VE", { timeZone, weekday:"long", day:"numeric", month:"long" })}</time>
      <button data-tour="ask" className="today-find" onClick={() => find()} aria-label={"¿Qué necesitas hacer en " + business + "?"}>
        <Search size={17}/> Buscar o preguntar a Saint <kbd>Ctrl K</kbd>
      </button>
    </header>
    <section className="ab-hero" data-period={period}>
      <Horizon period={period}/>
      <div><span className="ab-agent"><Sparkles size={16}/> Saint IA</span>
        <h1>¡{heading}{name && ", " + name}!</h1>
        <p>{summary}</p>
        {action && <>
          <p className="ab-prompt" title={action.sub}>{action.sub}</p>
          <Link className="btn btn-primary" to={action.to}>{action.label}<ArrowRight size={16}/></Link>
        </>}
      </div>
    </section>
    <section className="ab-stats" aria-label="Actividad del negocio">
      <Link to={waitingUrl}><MessagesSquare/><span><strong>{counts?.waiting ?? "—"}</strong>Por responder</span><ArrowUpRight/></Link>
      <Link to={ordersUrl}><Package/><span><strong>{orders.error ? "—" : orders.loading ? "…" : pending.length === 100 ? "≥100" : pending.length}</strong>Pedidos pendientes</span><ArrowUpRight/></Link>
      <Link to={jobsUrl}><CalendarClock/><span><strong>{jobLabel || (jobs.loading ? "…" : "—")}</strong>Próximo seguimiento</span><ArrowUpRight/></Link>
    </section>
    <section className="ab-work">
      <div className="ab-inbox">
        <div className="ab-title"><h2>Por atender</h2><Link to="/bandeja">Abrir bandeja</Link></div>
        {queue.map(({id,title,sub,to,meta,icon:Glyph,kind}) =>
          <Link key={id} className="ab-row" to={to} data-kind={kind}>
            <Glyph size={18}/><span><strong>{title}</strong><small>{sub}</small></span><small>{meta}</small><ChevronRight size={15}/>
          </Link>)}
        {unavailable && <p role="alert">Faltan datos por cargar. <button className="link-button" onClick={() => {
          if (orders.error) void reloadOrders();
          if (jobs.error) void reloadJobs();
          if (recent.error) void recent.reload();
          if (!counts) refresh(["counts"]);
        }}>Reintentar</button></p>}
        {!queue.length && !unavailable && <p className="muted">{loading || !counts ? "Consultando actividad…" : counts.waiting ? "Abre la bandeja para revisar los chats pendientes." : "No hay chats por responder, pedidos pendientes ni seguimientos programados."}</p>}
        {chats.some(c => !c.waiting_reply) && <>
          <h2 className="ab-recent">Chats recientes</h2>
          {chats.filter(c => !c.waiting_reply).map(c => <Link key={c.id} className="ab-row" to={"/bandeja/" + c.id}>
            <MessagesSquare size={18}/><span><strong>{contactName(c)}</strong><small>{previewText(c)}</small></span>
            <small>{c.last_message_at && timeAgo(c.last_message_at)}</small><ChevronRight size={15}/>
          </Link>)}
        </>}
      </div>
      <aside>
        {report && <Activity report={report}/>}
        {canEdit && usage.error && <section className="ab-card">Actividad semanal no disponible. <button className="link-button" onClick={() => void reloadUsage()}>Reintentar</button></section>}
        <section className="ab-card"><h2>Pagos de pedidos pendientes</h2>
          {orders.error ? <p>Sin datos de pago.</p> : pending.length ? <>
            <progress value={confirmed} max={pending.length} aria-label="Pedidos con pago verificado"/>
            <div className="ab-title"><span>{confirmed} verificados</span><span>{pending.length-confirmed} sin confirmar</span></div>
            {pending.length === 100 && <small>Últimos 100 pedidos pendientes</small>}
          </> : <p>{orders.loading ? "Consultando…" : "Sin pedidos pendientes"}</p>}
          <Link className="ab-detail" to={ordersUrl}>Revisar pedidos <ArrowRight size={15}/></Link>
        </section>
      </aside>
    </section>
  </>;
}
