import { Horizon } from "../components/Horizon";
import { useEffect, useRef, useState } from "react";
import {
  ArrowRight, ArrowUpRight, Check, ChevronRight, CircleCheck, Clock3, HandCoins,
  House, MessagesSquare, Monitor, RotateCcw, Smartphone, Sparkles, Store, X,
} from "lucide-react";

const themes = { ab: "Combinada", a: "Minimalista", b: "Asistente", c: "Ejecutiva" };
type Theme = keyof typeof themes;
const sections = [
  { title: "Inicio", icon: House, verb: "" },
  { title: "Chats", icon: MessagesSquare, verb: "Responder" },
  { title: "Pagos", icon: HandCoins, verb: "Verificar pago" },
  { title: "Seguimientos", icon: Clock3, verb: "Enviar seguimiento" },
];
const tasks = [
  { section: 1, name: "Ana Salas", time: "09:18", text: "¿Pueden entregar las flores antes de las 12?", action: "Voy a confirmar la disponibilidad con el repartidor. ¿En qué zona sería la entrega?" },
  { section: 2, name: "Lucas Ríos", time: "09:14", text: "Pedido #1048 · Ramo de peonías", action: "Transferencia de $85 · Referencia 4128. Confirma el ingreso en tu banco antes de marcarlo como recibido.", amount: 85 },
  { section: 1, name: "Sofía Mora", time: "09:06", text: "Necesito cambiar la dirección de mi pedido.", action: "Claro, Sofía. Envíame la dirección actualizada y reviso si aún podemos cambiar la ruta." },
  { section: 2, name: "Valeria Gil", time: "08:52", text: "Pedido #1047 · Orquídea blanca", action: "Transferencia de $120 · Referencia 3029. Confirma el ingreso en tu banco antes de marcarlo como recibido.", amount: 120 },
  { section: 2, name: "Pablo Vera", time: "08:41", text: "Pedido #1046 · Caja de rosas", action: "Transferencia de $75 · Referencia 7142. Confirma el ingreso en tu banco antes de marcarlo como recibido.", amount: 75 },
  ...["Luisa Marín", "Samuel Peña", "Clara Díaz", "Andrés León", "Isabel Rey"].map((name, i) => ({
    name, section: 3, time: (10 + i) + ":30", text: ["Decoración de boda", "Ramo de cumpleaños", "Arreglo para oficina", "Centro de mesa", "Ramo de tulipanes"][i],
    action: "Hola, " + name.split(" ")[0] + ". ¿Pudiste revisar la propuesta? Podemos ajustar las flores y la fecha de entrega.",
  })),
].map((task, id) => ({ ...task, id }));
type Task = typeof tasks[number];
const days = ["Vie", "Sáb", "Dom", "Lun", "Mar", "Mié", "Hoy"];
const revenue = [460, 710, 540, 820, 680, 940, 860];
const sales = [4, 7, 5, 9, 6, 10, 8];

function Trend({ total, executive }: { total: number; executive: boolean }) {
  const [orders, setOrders] = useState(false);
  const values = orders ? sales : [...revenue.slice(0, -1), total];
  const y = (n: number) => 128 - n * (orders ? 11 : .1);
  const path = values.map((v, i) => (i ? "L" : "M") + (12 + i * 76) + " " + y(v)).join(" ");
  const label = (n: number) => (orders ? "" : "$") + n;
  return <section className="trend box">
    <div className="between">
      <h2>Últimos 7 días</h2>
      <button className="metric" onClick={() => setOrders(!orders)}>{orders ? "Ver cobros" : "Ver pedidos"}</button>
    </div>
    <div className="total">{label(values.reduce((sum, v) => sum + v, 0))} <small>{orders ? "pedidos" : "cobrados"}</small></div>
    <svg className="plot" viewBox="0 0 480 142" role="img" aria-label={values.map((v, i) => days[i] + " " + label(v)).join(", ")}>
      {[18, 73, 128].map(y => <path key={y} d={"M0 " + y + " h480"} stroke="currentColor" strokeDasharray="4 4" opacity=".16"/>)}
      {executive ? <>
        <defs><linearGradient id="fade" x2="0" y2="1"><stop stopColor="currentColor" stopOpacity=".23"/><stop offset="1" stopColor="currentColor" stopOpacity="0"/></linearGradient></defs>
        <path fill="url(#fade)" d={path + " L468 132 H12 Z"}/>
        <path d={path} fill="none" stroke="currentColor" strokeWidth="3" strokeLinejoin="round"/>
        {values.map((v,i) => <circle key={i} cx={12 + i * 76} cy={y(v)} r="5" fill="white" stroke="currentColor" strokeWidth="3"><title>{label(v)}</title></circle>)}
      </> : values.map((v,i) => <rect key={i} x={i * 68 + 13} y={y(v)} width="42" height={128 - y(v)} rx="7" fill="currentColor" opacity={i === 6 ? 1 : .24}><title>{label(v)}</title></rect>)}
    </svg>
    <div className="between days">{days.map(day => <span key={day}>{day}</span>)}</div>
  </section>;
}

function initialTheme(): Theme {
  const key = location.hash.slice(1);
  return key === "a" || key === "b" || key === "c" ? key : "ab";
}

export function Concepts() {
  const [theme, setTheme] = useState(initialTheme);
  const [mobile, setMobile] = useState(false);
  const [section, setSection] = useState(0);
  const [done, setDone] = useState<number[]>([]);
  const [active, setActive] = useState<Task | null>(null);
  const [notice, setNotice] = useState("");
  const dialog = useRef<HTMLDialogElement>(null);
  const view = useRef<HTMLDivElement>(null);
  const remaining = tasks.filter(t => !done.includes(t.id));
  const group = (n: number) => remaining.filter(t => t.section === n);
  const amount = group(2).reduce((sum, t) => sum + ("amount" in t ? t.amount : 0), 0);
  const total = 1140 - amount;
  const executive = theme === "c";
  const combined = theme === "ab";
  const assistant = combined || theme === "b";
  const first = remaining[0];
  const name = first?.name.split(" ")[0];
  const suggestion = first && (first.section === 1
    ? "Responder a " + name
    : first.section === 2
      ? "Revisar pago de " + name
      : "Retomar contacto con " + name);
  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(""), 3200);
    return () => window.clearTimeout(timer);
  }, [notice]);
  function go(n: number) {
    setSection(n);
    setNotice("");
    if (view.current) view.current.scrollTop = 0;
  }
  useEffect(() => {
    const update = () => { setTheme(initialTheme()); go(0); };
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  useEffect(() => {
    if (active && !dialog.current?.open) dialog.current?.showModal();
  }, [active]);
  const open = setActive;
  function resolve() {
    if (!active) return;
    setDone(ids => [...ids, active.id]);
    setNotice("Simulación completada · " + active.name);
    dialog.current?.close();
  }
  const list = section ? group(section) : executive ? [...group(2), ...group(1), ...group(3)] : remaining;
  const queue = <section className="queue box">
    <div className="between">
      <h2>{section ? "Pendientes" : executive ? "Prioridad de cobro" : "Por atender"} <small>{list.length}</small></h2>
      {section !== 0 && <button className="metric" onClick={() => go(0)}>Volver al inicio</button>}
    </div>
    {list.map(t => {
      const Glyph = sections[t.section].icon;
      return <button className="row" key={t.id} onClick={() => open(t)}>
        <span className={"badge k" + t.section}><Glyph size={18}/></span>
        <span className="customer"><b>{t.name}</b><small>{t.text}</small></span>
        <span className="when">{"amount" in t ? "$" + t.amount : t.time}</span><ChevronRight size={15}/>
      </button>;
    })}
    {!list.length && <p className="clear"><CircleCheck/> Todo al día</p>}
  </section>;
  const tiles = <div className="tiles">{sections.slice(1).map(({title, icon: Icon}, i) =>
    <button key={title} onClick={() => go(i+1)}>
      <span className={"badge k" + (i+1)}><Icon size={19}/></span>
      <span><b>{group(i+1).length}</b> {group(i+1).length === 1 ? ["chat", "pago", "seguimiento"][i] : ["chats", "pagos", "seguimientos"][i]}</span>
      <ArrowUpRight size={17}/>
    </button>)}</div>;
  return <div className="lab">
    <header className="switcher">
      <span className="caption">Saint <span>/</span> Propuestas</span>
      <div role="group" aria-label="Diseño">
        {(Object.keys(themes) as Theme[]).map(key => <button key={key} aria-pressed={theme === key} onClick={() => {
          history.replaceState(null,"","#" + key); setTheme(key); go(0);
        }}>{key === "ab" ? "A+B" : key.toUpperCase()} <span>{themes[key]}</span></button>)}
      </div>
      <div className="devices" role="group" aria-label="Ancho de vista">
        <button aria-label="Escritorio" title="Escritorio" aria-pressed={!mobile} onClick={() => setMobile(false)}><Monitor size={17}/></button>
        <button aria-label="Móvil" title="Móvil" aria-pressed={mobile} onClick={() => setMobile(true)}><Smartphone size={17}/></button>
      </div>
      <button title="Restablecer ejemplo" aria-label="Restablecer ejemplo" onClick={() => { setDone([]); go(0); setNotice("Ejemplo restablecido"); }}><RotateCcw size={16}/></button>
    </header>
    <div ref={view} className={"viewport " + (mobile ? "mobile" : "")}>
      <div className={combined ? "app a ab" : "app " + theme}>
        <nav aria-label="Navegación de ejemplo">
          <img src="/logo-saint.png" alt="Saint"/>
          <div className="shop"><Store size={17}/> Flora Estudio</div>
          {sections.map(({title,icon: Icon}, i) => <button key={title} aria-current={section === i ? "page" : undefined} onClick={() => go(i)}>
            <Icon size={18}/>{title}{i > 0 && <small>{group(i).length}</small>}
          </button>)}
          <span className="avatar">AR</span>
        </nav>
        <main>
          <div className="between context"><span>Flora Estudio</span><span>Datos de ejemplo</span></div>
          {section !== 0 ? <><h1>{sections[section].title}</h1>{queue}</> : <>
            {assistant ? <section className="morning">
              <Horizon/>
              <div><b><Sparkles size={16}/> Saint IA</b>
                <h1>Buenos días, Andrés.</h1>
                <p>Atendí 47 conversaciones y recibí 8 pedidos. {first ? remaining.length === 1 ? "Te queda una tarea." : "Te quedan " + remaining.length + " tareas." : "Tu equipo está al día."}</p>
                {combined && first && <p className="next-task">{first.text}</p>}
                {first && <button className="primary" onClick={() => open(first)}>{combined ? suggestion : "Continuar con " + name} <ArrowRight size={17}/></button>}
              </div>
            </section> : <>
              <h1>{executive ? "Resumen comercial" : "Buenos días, Andrés."}</h1>
              <p className="sub">{executive ? "Hoy · Ventas y atención" : "Saint atendió 47 conversaciones y recibió 8 pedidos hoy."}</p>
            </>}
            {executive ? <div className="kpis">
              <div>Cobrado hoy<strong>${total}</strong></div>
              <button onClick={() => go(2)}>Por verificar<strong>${amount}</strong></button>
              <div>Pedidos<strong>8</strong></div><div>Conversaciones<strong>47</strong></div>
            </div> : tiles}
            <div className="columns">
              {queue}
              <aside>
                <Trend total={total} executive={executive}/>
                <section className="balance box"><h2>Cobros de hoy</h2>
                  <progress aria-label="Importe verificado" max={1140} value={total}/>
                  <div className="between"><span>${total} verificados</span><span>${amount} pendientes</span></div>
                  {amount > 0 && <button className="metric" onClick={() => go(2)}>Revisar pagos <ArrowRight size={15}/></button>}
                </section>
              </aside>
            </div>
          </>}
          <div role="status" className="notice">{notice}</div>
        </main>
        <dialog ref={dialog} aria-labelledby="detail-title" onClose={() => setActive(null)}>
          {active && <>
            <div className="between"><small>Simulación · {sections[active.section].title}</small><button aria-label="Cerrar" onClick={() => dialog.current?.close()}><X size={19}/></button></div>
            <h2 id="detail-title">{active.name}</h2>
            <p>{active.text}</p>
            <div className="draft">{active.section !== 2 && <b>Borrador de Saint</b>}{active.action}</div>
            <p className="hint">Solo datos de ejemplo. No se envían mensajes ni se registran pagos reales.</p>
            <button className="primary" onClick={resolve}><Check size={17}/>{sections[active.section].verb}</button>
          </>}
        </dialog>
      </div>
    </div>
  </div>;
}
