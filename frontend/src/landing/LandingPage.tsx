import { HeroArtwork } from "../components/HeroArtwork";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight, ArrowUpRight, BookOpen, Check, ChevronDown,
  CircleCheck, Heart, Menu, MessageCircle, MessagesSquare, PackageCheck, UserRound,
  RotateCcw, Sparkles, Store, X,
} from "lucide-react";
import { Logo } from "../components/Logo";
import { StatusPill } from "../components/Feedback";
import { demoOrders, FAQ_ITEMS, DEMO_BUSINESS, PRICING_PLANS } from "./landingData";
import type { DemoOrder } from "./landingData";
import { measure, useTrial } from "./conversion";
import { Cases, Features, ModelShowcase } from "./ProductSections";
import "./landing.css";

const navigation = [
  ["demo", "Demo interactiva"], ["como-funciona", "Cómo funciona"],
  ["contacto", "Planes"], ["preguntas", "Preguntas frecuentes"],
];

const steps = [
  [Store, "Crea tu cuenta", "Regístrate con tu correo y añade el nombre de tu negocio."],
  [MessagesSquare, "Conecta Instagram o WhatsApp", "Vincula tu cuenta profesional de Instagram o el número de WhatsApp de tu negocio."],
  [BookOpen, "Sube tu catálogo", "Añade tu PDF, precios y horarios para que Saint sepa qué responder."],
  [PackageCheck, "Prueba tu agente", "Pregunta por un producto, revisa la respuesta y activa la atención automática."],
] as const;

const whatsapp = (message: string) => "https://wa.me/584124053593?text=" + encodeURIComponent(message);

function Signup({ placement, label = "Probar gratis" }: { placement: string; label?: string }) {
  return (
    <Link className="lp-action" to="/registro" onClick={() => measure("signup_click", { placement })}>
      {label}<ArrowRight size={18} />
    </Link>
  );
}

function Navigation() {
  const [open, setOpen] = useState(false);
  const [scrolled, setScrolled] = useState(false);
  useEffect(() => {
    const update = () => setScrolled(window.scrollY > 8);
    update();
    window.addEventListener("scroll", update, { passive: true });
    return () => window.removeEventListener("scroll", update);
  }, []);
  const toggle = useRef<HTMLButtonElement>(null);
  const firstLink = useRef<HTMLAnchorElement>(null);
  useEffect(() => {
    if (open) firstLink.current?.focus({ preventScroll: true });
  }, [open]);
  return (
    <header className="lp-nav" data-solid={open || scrolled} onKeyDown={event => {
      if (event.key === "Escape" && open) { setOpen(false); toggle.current?.focus(); }
    }} onBlur={event => {
      if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false);
    }}>
      <div className="lp-wrap lp-nav-inner">
        <a href="#inicio" aria-label="Saint, ir al inicio" onClick={() => setOpen(false)}><Logo width={96} /></a>
        <nav id="lp-menu" data-open={open} aria-label="Navegación principal">
          {navigation.map(([id, label], index) => <a ref={index === 0 ? firstLink : undefined} href={"#" + id} key={id} onClick={() => {
            setOpen(false);
            if (id === "demo") measure("demo_open", { placement: "navigation" });
          }}>{label}</a>)}
        </nav>
        <div className="lp-access">
          <Link to="/iniciar-sesion">Entrar</Link>
          <Signup placement="navigation" />
          <button ref={toggle} className="lp-menu-toggle" aria-controls="lp-menu" aria-expanded={open}
            aria-label={open ? "Cerrar menú" : "Abrir menú"} onClick={() => setOpen(!open)}>
            {open ? <X /> : <Menu />}
          </button>
        </div>
      </div>
    </header>
  );
}

const voiceBars = [7, 11, 17, 9, 21, 14, 6, 11, 19, 24, 14, 8, 12, 18, 23, 11, 7, 14, 19, 10, 6, 13, 16, 8];

function ChatHints() {
  return (
    <div className="lp-chat-hints" aria-hidden="true">
      <div className="lp-hint-left">
        <div className="lp-social lp-story">
          <UserRound />
          <Heart />
        </div>
      </div>
      <div className="lp-hint-right">
        <div className="lp-voice">
          <span />
          <svg viewBox="0 0 120 26">
            {["track", "played"].map(layer => (
              <g key={layer} className={`lp-${layer}`}>
                {voiceBars.map((height, i) => (
                  <rect key={i} x={5 * i} y={13 - height / 2} width="3.3" height={height} rx="1.65" />
                ))}
              </g>
            ))}
          </svg>
        </div>
      </div>
      <div className="lp-hint-lower-left">
        <div className="lp-typing">
          <span><i /><i /><i /></span>
          <div className="lp-chat-lines" />
        </div>
        <div className="lp-message">
          <div className="lp-chat-lines" />
          <svg viewBox="0 0 24 12" fill="none" stroke="currentColor" strokeWidth="2.3">
            <path d="m1 6 4 4 9-9M8 6l4 4 9-9" />
          </svg>
        </div>
      </div>
      <div className="lp-hint-lower-right">
        <div className="lp-social lp-reel">
          <svg viewBox="0 0 24 24" fill="none" stroke="white" strokeWidth="1.8" strokeLinejoin="round">
            <rect x="2" y="2" width="20" height="20" rx="6" />
            <path d="M2 9h20M7 2l4 7m3-7 4 7" />
            <path fill="white" stroke="none" d="M10 12v7l6-3.5z" />
          </svg>
          <MessageCircle />
        </div>
      </div>
    </div>
  );
}

const filters = ["Todos", "Por atender", "Completados", "Cancelados"] as const;
type Filter = (typeof filters)[number];
function matches(order: DemoOrder, filter: Filter) {
  switch (filter) {
    case "Por atender": return order.status === "Pago por verificar" || order.status === "Confirmado";
    case "Completados": return order.status === "Completado";
    case "Cancelados": return order.status === "Cancelado";
    default: return true;
  }
}

function Demo() {
  const [orders, setOrders] = useState(() => demoOrders());
  const [expanded, setExpanded] = useState(false);
  const chooser = useRef<HTMLButtonElement>(null);
  const [selected, setSelected] = useState(DEMO_BUSINESS.order.id);
  const [filter, setFilter] = useState<Filter>("Todos");
  const filtered = orders.filter(o => matches(o, filter));
  const order = filtered.find(o => o.id === selected) ?? filtered[0];
  function update(status: DemoOrder["status"]) {
    setOrders(orders.map(o => o.id === order.id ? { ...o, status } : o));
    setSelected(order.id);
    setFilter("Todos");
    setExpanded(false);
    if (status === "Confirmado") measure("demo_verify", { scenario: DEMO_BUSINESS.id });
    if (status === "Completado") measure("demo_complete", { scenario: DEMO_BUSINESS.id });
  }
  return (
    <section id="demo" className="lp-block lp-demo">
      <div className="lp-wrap">
        <div className="lp-heading">
          <span className="lp-label">Demo interactiva</span>
          <h2>Así llega un pedido a tu equipo</h2>
          <p>Elige un pedido, verifica el pago y completa la venta. Todo ocurre con datos de ejemplo.</p>
        </div>
        <div className="lp-panel">
          <div className="lp-bar">
            <strong><Store size={19} />{DEMO_BUSINESS.business}</strong>
              <button onClick={() => {
              setOrders(demoOrders()); setSelected(DEMO_BUSINESS.order.id); setFilter("Todos");
                setExpanded(false);
            }}><RotateCcw size={15} />Restablecer datos de ejemplo</button>
          </div>
          <div className="lp-columns">
            <button className="lp-chooser" ref={chooser} aria-expanded={expanded} aria-controls="demo-orders"
              onClick={() => setExpanded(!expanded)}>
              {expanded ? "Ocultar pedidos" : "Cambiar pedido"} <ChevronDown size={17} />
            </button>
            <div className="lp-list" id="demo-orders" data-open={expanded}>
              <div className="lp-filters" role="group" aria-label="Filtrar pedidos">
                {filters.map(f => <button key={f} aria-pressed={f === filter} onClick={() => setFilter(f)}>
                  {f} {orders.filter(o => matches(o, f)).length}
                </button>)}
              </div>
              <div className="lp-rows">
                {filtered.map(o => (
                  <button key={o.id} aria-pressed={o.id === order.id} onClick={() => {
                    setSelected(o.id);
                    setExpanded(false);
                    if (expanded) chooser.current?.focus({ preventScroll: true });
                  }}>
                    <span><strong>{o.customer}</strong> {o.id}<small>{o.status} · {o.time}</small></span>
                    <b>${o.total}</b>
                  </button>
                ))}
              </div>
            </div>
            <div className="lp-detail" aria-live="polite">
              {!order ? <>
                <p>No hay pedidos en este estado.</p>
                <button className="lp-action lp-outline" onClick={() => { setFilter("Todos"); setExpanded(true); }}>Ver todos</button>
              </> : <>
                <div className="lp-between">
                  <h3>Pedido {order.id}</h3>
                  <StatusPill tone={order.status === "Cancelado" ? "danger" : order.status === "Pago por verificar" ? "warn" : "success"} dot>
                    {order.status}
                  </StatusPill>
                </div>
                <p>{order.customer} · {order.paymentMethod}</p>
                <div className="lp-lines">
                  {order.items.map(item => <div key={item.name} className="lp-between">
                    <span>{item.qty} × {item.name}</span><b>${item.subtotal}</b>
                  </div>)}
                </div>
                <div className="lp-between"><strong>Total</strong><strong>${order.total}</strong></div>
                {order.status === "Completado" ? (
                  <div className="lp-result"><CircleCheck size={20} /> Pedido completado. Prueba ahora con tu catálogo.</div>
                ) : order.status === "Cancelado" ? <p>Selecciona otro pedido o restablece los ejemplos.</p> : <>
                  <p className="lp-hint">{order.status === "Confirmado" ? "Pago verificado. Ya puedes completar el pedido." : "En tu negocio, comprueba que recibiste el pago antes de confirmar."}</p>
                  <div className="lp-actions">
                    {order.status === "Confirmado"
                      ? <button className="lp-action" onClick={() => update("Completado")}>Marcar completado</button>
                      : <button className="lp-action" onClick={() => update("Confirmado")}>Verificar pago</button>}
                    <button className="lp-cancel" onClick={() => update("Cancelado")}>Cancelar pedido</button>
                  </div>
                </>}
              </>}
            </div>
          </div>
        </div>
        <Signup placement="demo" label="Probar gratis con mi negocio" />
      </div>
    </section>
  );
}

function Plans() {
  const [annual, setAnnual] = useState(false);
  return (
    <section id="contacto" className="lp-block lp-plans">
      <div className="lp-wrap">
        <div className="lp-heading">
          <span className="lp-label">Planes y precios</span>
          <h2>Elige según tus canales de venta</h2>
          <p>Prueba Saint gratis antes de elegir un plan.</p>
        </div>
        <div className="lp-segments" role="group" aria-label="Ciclo de facturación">
          <button aria-pressed={!annual} onClick={() => setAnnual(false)}>Mensual</button>
          <button aria-pressed={annual} onClick={() => setAnnual(true)}>Anual <span>−20%</span></button>
        </div>
        <div className="lp-cards">
          {PRICING_PLANS.map(plan => {
            const price = annual ? plan.annualMonthlyPrice : plan.monthlyPrice;
            const offer = annual ? "anual ($" + plan.annualTotal + "/año)" : "mensual ($" + price + "/mes)";
            const message = "Hola, me interesa el " + plan.name + " de Saint en modalidad " + offer + ".";
            return (
              <article key={plan.id} className={plan.featured ? "lp-featured" : ""}>
                <div className="lp-between"><h3>{plan.name}</h3>{plan.badge && <StatusPill tone="ice">{plan.badge}</StatusPill>}</div>
                <p>{plan.tagline}</p>
                <div className="lp-price" aria-live="polite">
                  <strong>${price}</strong> USD / mes
                  <small>{annual ? `Pago anual de $${plan.annualTotal.toLocaleString("es-VE")} · Ahorras $${plan.annualSavings}` : "Facturación mensual"}</small>
                </div>
                <Signup placement={`pricing_${plan.id}`} />
                <ul>
                  <li><Check size={17}/>{plan.channels.join(" · ")}</li>
                  {plan.features.map(f => <li key={f}><Check size={17}/>{f}</li>)}
                </ul>
                <a className="lp-plan-contact" href={whatsapp(message)} target="_blank" rel="noreferrer"
                  onClick={() => measure("plan_contact", { plan: plan.id, cycle: annual ? "annual" : "monthly" })}>
                  Consultar {plan.name} por WhatsApp <ArrowUpRight size={17} />
                </a>
              </article>
            );
          })}
        </div>
      </div>
    </section>
  );
}

export function LandingPage() {
  const trial = useTrial();
  const hero = useRef<HTMLElement>(null);
  const seen = useRef(false);
  useEffect(() => {
    const element = hero.current;
    if (!element) return;
    let frame = 0;
    let previous = -1;
    const paint = () => {
      frame = 0;
      const { top, height } = element.getBoundingClientRect();
      // En ventanas bajas permite leer el contenido completo antes del fundido.
      const distance = Math.min(height, window.innerHeight);
      if (!distance) return;
      const progress = Math.max(0, Math.min(1, (distance - height - top) / distance));
      if (progress === previous) return;
      previous = progress;
      element.style.setProperty("--hero-exit", String(progress));
      element.dataset.outside = String(progress === 1);
    };
    const schedule = () => {
      if (!frame) frame = window.requestAnimationFrame(paint);
    };
    paint();
    window.addEventListener("scroll", schedule, { passive: true });
    window.addEventListener("resize", schedule);
    return () => {
      window.cancelAnimationFrame(frame);
      window.removeEventListener("scroll", schedule);
      window.removeEventListener("resize", schedule);
    };
  }, []);
  useEffect(() => {
    const title = document.title;
    document.title = "Saint | Agente de IA para vender por WhatsApp e Instagram";
    if (!seen.current) {
      seen.current = true;
      measure("landing_view");
      const hash = window.location.hash.slice(1);
      if (hash) document.getElementById(hash)?.scrollIntoView();
    }
    return () => { document.title = title; };
  }, []);
  return (
    <div className="lp-root">
      <Navigation />
      <main>
        <section className="lp-hero saint-sky" id="inicio" ref={hero}>
          <HeroArtwork />
          <ChatHints />
          <div className="lp-wrap lp-copy">
            <span className="lp-label"><Sparkles size={17} /> Agente de ventas con IA</span>
            <h1>Convierte tus chats <em>en pedidos.</em></h1>
            <p>Saint responde con tus precios en WhatsApp e Instagram y reúne los datos del pedido. Tu equipo verifica el pago y confirma la venta.</p>
            <div className="lp-choices">
              <Signup placement="hero" />
              <a href="#demo" onClick={() => measure("demo_open", { placement: "hero" })}>Probar un pedido de ejemplo <span aria-hidden="true">↓</span></a>
            </div>
            <small><CircleCheck size={16} />{trial ? `Prueba gratis · ${trial}` : "Crea tu cuenta para empezar la prueba gratuita"}</small>
          </div>
        </section>
        <Demo />
        <Cases />
        <section id="como-funciona" className="lp-block">
          <div className="lp-wrap">
            <div className="lp-heading">
              <span className="lp-label">Cómo funciona</span>
              <h2>Configura Saint en unos 5 minutos</h2>
              <p>Ten a mano tu catálogo y el acceso a Instagram o WhatsApp. La verificación de Meta puede tomar más tiempo.</p>
            </div>
            <div className="lp-steps">
              {steps.map(([Symbol, title, text], index) => (
                <article key={title}>
                  <div><Symbol size={23} /><span>0{index + 1}</span></div>
                  <h3>{title}</h3><p>{text}</p>
                </article>
              ))}
            </div>
            <div className="lp-start"><Signup placement="setup" /></div>
          </div>
        </section>
        <Features />
        <details className="lp-model-info"><summary>Conoce los modelos de IA disponibles</summary><ModelShowcase /></details>
        <Plans />
        <section id="preguntas" className="lp-block">
          <div className="lp-wrap lp-faq">
            <div>
              <span className="lp-label">Antes de empezar</span>
              <h2>Preguntas frecuentes</h2>
              <a href={whatsapp("Hola, tengo una pregunta sobre Saint para mi negocio.")} target="_blank" rel="noreferrer"
                onClick={() => measure("sales_contact", { placement: "faq" })}>
                <MessageCircle size={18} /> Hablar por WhatsApp
              </a>
            </div>
            <div>
              {FAQ_ITEMS.map(([q, answer], i) => <details key={q}>
                <summary>{q}<ChevronDown size={18}/></summary>
                <p>{i === 1 && trial && `La prueba incluye ${trial}, lo que ocurra primero. `}{answer}</p>
              </details>)}
            </div>
          </div>
        </section>
        <section className="lp-close">
          <div className="lp-wrap">
            <div>
              <h2>Prueba Saint con tu catálogo</h2>
              <p>{trial ? `Tienes ${trial}, lo que ocurra primero.` : "Crea tu cuenta para configurar tu agente."}</p>
            </div>
            <Signup placement="closing" />
          </div>
        </section>
      </main>
      <footer className="lp-wrap">
        <a href="#inicio" aria-label="Volver al inicio"><Logo width={84} /></a>
        <small>© {new Date().getFullYear()} Saint Agente IA · Desarrollado por Rekreuz</small>
      </footer>
    </div>
  );
}
