/**
 * Página de aterrizaje oficial de Saint Agente IA (/).
 *
 * Trae la experiencia completa de https://landing-page-know.vercel.app/ integrada
 * directamente al proyecto y conectada a /iniciar-sesion y /registro.
 */
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { Icon } from "../components/Icon";
import { Logo } from "../components/Logo";
import {
  COMPARISON_ROWS,
  FAQ_ITEMS,
  HERO_SCENARIOS,
  HOW_STEPS,
  INITIAL_DEMO_ORDERS,
  ORDER_FLOW_PILLS,
  PRICING_PLANS,
  USE_CASES,
} from "./landingData";
import type { DemoOrder } from "./landingData";
import "./landing.css";

export function LandingPage() {
  const [mobileMenu, setMobileMenu] = useState(false);

  // Hero animated demo
  const [scenarioId, setScenarioId] = useState(HERO_SCENARIOS[0].id);
  const [visibleCount, setVisibleCount] = useState(1);
  const [paused, setPaused] = useState(false);

  const scenario = HERO_SCENARIOS.find((s) => s.id === scenarioId) ?? HERO_SCENARIOS[0];

  useEffect(() => {
    setVisibleCount(1);
  }, [scenarioId]);

  useEffect(() => {
    if (paused) return;
    const timer = window.setInterval(() => {
      setVisibleCount((c) => (c >= scenario.messages.length ? 1 : c + 1));
    }, 2400);
    return () => window.clearInterval(timer);
  }, [paused, scenario.messages.length]);

  // Interactive Panel Demo (#demo)
  const [orders, setOrders] = useState<DemoOrder[]>(INITIAL_DEMO_ORDERS);
  const [filter, setFilter] = useState<"all" | "pending" | "done" | "canceled">("all");
  const [selectedOrderId, setSelectedOrderId] = useState(INITIAL_DEMO_ORDERS[0].id);

  const filteredOrders = orders.filter((o) => {
    if (filter === "pending") return o.status === "Pago por verificar" || o.status === "Confirmado";
    if (filter === "done") return o.status === "Completado";
    if (filter === "canceled") return o.status === "Cancelado";
    return true;
  });

  const selectedOrder = orders.find((o) => o.id === selectedOrderId) ?? orders[0];

  function updateOrder(id: string, patch: Partial<DemoOrder>) {
    setOrders((prev) => prev.map((o) => (o.id === id ? { ...o, ...patch } : o)));
  }

  // Use cases & FAQ
  const [activeCaseId, setActiveCaseId] = useState(USE_CASES[0].id);
  const activeCase = USE_CASES.find((c) => c.id === activeCaseId) ?? USE_CASES[0];
  const [openFaq, setOpenFaq] = useState<number>(0);
  const [billingCycle, setBillingCycle] = useState<"monthly" | "annual">("annual");

  const pendingCount = orders.filter((o) => o.status === "Pago por verificar" || o.status === "Confirmado").length;
  const doneCount = orders.filter((o) => o.status === "Completado").length;
  const canceledCount = orders.filter((o) => o.status === "Cancelado").length;

  return (
    <div className="lp-root">
      {/* Navbar */}
      <header className="lp-nav">
        <div className="lp-container lp-nav-inner">
          <a href="#inicio" aria-label="Saint, ir al inicio" style={{ textDecoration: "none" }}>
            <Logo width={104} />
          </a>

          <nav className="lp-nav-links" aria-label="Navegación principal">
            <a href="#inicio">Inicio</a>
            <a href="#como-funciona">Cómo funciona</a>
            <a href="#caracteristicas">Características</a>
            <a href="#contacto">Contacto</a>
            <a href="#preguntas">Preguntas frecuentes</a>
          </nav>

          <div className="lp-nav-actions">
            <Link to="/iniciar-sesion" className="lp-btn lp-btn-secondary">
              Iniciar sesión
            </Link>
            <Link to="/registro" className="lp-btn lp-btn-primary">
              Crear cuenta
            </Link>
          </div>

          <button
            type="button"
            className="lp-menu-btn"
            aria-label="Abrir menú"
            aria-expanded={mobileMenu}
            onClick={() => setMobileMenu((v) => !v)}
          >
            <Icon name={mobileMenu ? "close" : "more"} size={20} />
          </button>
        </div>
      </header>

      {mobileMenu && (
        <div className="lp-mobile-menu">
          <a href="#inicio" onClick={() => setMobileMenu(false)}>Inicio</a>
          <a href="#como-funciona" onClick={() => setMobileMenu(false)}>Cómo funciona</a>
          <a href="#caracteristicas" onClick={() => setMobileMenu(false)}>Características</a>
          <a href="#contacto" onClick={() => setMobileMenu(false)}>Contacto</a>
          <a href="#preguntas" onClick={() => setMobileMenu(false)}>Preguntas frecuentes</a>
          <div className="row" style={{ gap: 8, marginTop: 6 }}>
            <Link to="/iniciar-sesion" className="lp-btn lp-btn-secondary" style={{ flex: 1 }}>
              Iniciar sesión
            </Link>
            <Link to="/registro" className="lp-btn lp-btn-primary" style={{ flex: 1 }}>
              Crear cuenta
            </Link>
          </div>
        </div>
      )}

      {/* Hero (#inicio) */}
      <section id="inicio" className="lp-hero">
        <div className="lp-container lp-hero-grid">
          <div>
            <h1>Tu agente comercial con IA auditable para WhatsApp e Instagram.</h1>
            <p className="lp-hero-sub">
              Saint Agente IA entiende mensajes, notas de voz, imágenes y documentos, responde con tu
              catálogo real, organiza clientes en tu CRM y embudo, agenda citas, genera cotizaciones y
              te deja probar cada cambio en Control de calidad antes de hablar con tus clientes.
            </p>
            <div className="lp-hero-ctas">
              <Link to="/registro" className="lp-btn lp-btn-primary lp-btn-lg">
                Empezar gratis
              </Link>
              <a href="#como-funciona" className="lp-btn lp-btn-secondary lp-btn-lg">
                Descubre cómo funciona
              </a>
            </div>
            <div className="lp-hero-bullets">
              <div className="lp-hero-bullet">
                <span className="lp-icon-box"><Icon name="clock" size={18} /></span>
                <span>WhatsApp, Instagram y notas de voz 24/7</span>
              </div>
              <div className="lp-hero-bullet">
                <span className="lp-icon-box"><Icon name="package" size={18} /></span>
                <span>CRM, embudos, agenda y cotizaciones incluidos</span>
              </div>
              <div className="lp-hero-bullet">
                <span className="lp-icon-box"><Icon name="shield" size={18} /></span>
                <span>IA con pruebas QA y pagos verificados por ti</span>
              </div>
            </div>
          </div>

          <div className="lp-demo-wrap">
            <div className="lp-pills" role="tablist" aria-label="Ejemplos por rubro">
              {HERO_SCENARIOS.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  role="tab"
                  aria-selected={scenarioId === s.id}
                  className={scenarioId === s.id ? "lp-pill-btn active" : "lp-pill-btn"}
                  onClick={() => setScenarioId(s.id)}
                >
                  {s.label}
                </button>
              ))}
            </div>

            <div className="lp-phone-stage">
              <div className="lp-phone">
                <div className="lp-phone-screen">
                  <div className="lp-phone-head">
                    <div className="lp-phone-biz">
                      <span className="lp-phone-avatar">{scenario.initials}</span>
                      <div>
                        <strong>{scenario.business}</strong>
                        <small>{paused ? "en pausa" : "en línea · Saint Agente IA"}</small>
                      </div>
                    </div>
                    <img src="/favicon.png" alt="Saint" width={24} height={24} style={{ objectFit: "contain" }} />
                  </div>
                  <div className="lp-phone-body">
                    {scenario.messages.slice(0, visibleCount).map((m, idx) => (
                      <div
                        key={idx}
                        className={m.sender === "client" ? "lp-chat-msg lp-chat-client" : "lp-chat-msg lp-chat-agent"}
                      >
                        <div>{m.text}</div>
                        {m.list && (
                          <ul className="lp-chat-list">
                            {m.list.map((item) => (
                              <li key={item}>{item}</li>
                            ))}
                          </ul>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              </div>

              <div className="lp-order-float" aria-label="Resumen de pedido en vivo">
                <div className="lp-order-float-head">
                  <div>
                    <strong style={{ color: "#092b68" }}>Pedido {scenario.orderNumber}</strong>
                    <div style={{ fontSize: "0.72rem", color: "#64748b" }}>Panel de {scenario.business}</div>
                  </div>
                  <span className="pill pill-ice" style={{ fontSize: "0.7rem" }}>Nuevo</span>
                </div>
                {scenario.items.map((it) => (
                  <div key={it.qty} className="lp-order-row">
                    <span>{it.qty}</span>
                    <strong>{it.price}</strong>
                  </div>
                ))}
                <div style={{ marginTop: 6, paddingTop: 6, borderTop: "1px solid #e3e9f5", fontSize: "0.74rem", color: "#64748b" }}>
                  {scenario.delivery}
                </div>
              </div>
            </div>

            <div className="lp-demo-controls">
              <span>Demostración ilustrativa con negocios ficticios</span>
              <button type="button" className="lp-ctrl-btn" onClick={() => setPaused((p) => !p)}>
                {paused ? "Reanudar" : "Pausar"}
              </button>
              <button type="button" className="lp-ctrl-btn" onClick={() => setVisibleCount(1)}>
                Reiniciar
              </button>
            </div>
          </div>
        </div>
      </section>

      {/* Problema vs Solución */}
      <section className="lp-section lp-section-white">
        <div className="lp-container">
          <div className="lp-section-head">
            <h2>Vender por WhatsApp no debería depender de que alguien esté pegado al teléfono.</h2>
            <p>
              Saint Agente IA se encarga de lo repetitivo para que tu equipo dedique su tiempo a
              preparar, entregar y hacer crecer el negocio.
            </p>
          </div>

          <div className="lp-compare">
            <div className="lp-compare-row lp-compare-head">
              <div className="lp-compare-cell">Cuando todo es manual</div>
              <div className="lp-compare-cell lp-compare-cell-right">Con Saint Agente IA</div>
            </div>
            {COMPARISON_ROWS.map((row) => (
              <div key={row.manualTitle} className="lp-compare-row">
                <div className="lp-compare-cell">
                  <strong style={{ display: "block", color: "#092b68", marginBottom: 4 }}>{row.manualTitle}</strong>
                  <span style={{ color: "#64748b", fontSize: "0.92rem" }}>{row.manualDesc}</span>
                </div>
                <div className="lp-compare-cell lp-compare-cell-right">
                  <span className="lp-check-badge"><Icon name="check" size={13} /></span>
                  <span style={{ color: "#111b33", fontSize: "0.94rem", fontWeight: 500 }}>{row.saintDesc}</span>
                </div>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Cómo funciona (#como-funciona) */}
      <section id="como-funciona" className="lp-section">
        <div className="lp-container">
          <div className="lp-section-head">
            <h2>De tu catálogo a tu primer pedido automático, en cuatro pasos</h2>
            <p>No necesitas conocimientos técnicos. Si sabes usar WhatsApp, sabes usar Saint Agente IA.</p>
          </div>

          <div className="lp-steps">
            {HOW_STEPS.map((st) => (
              <article key={st.num} className="lp-step-card">
                <span className="lp-step-num">{st.num}</span>
                <h3>{st.title}</h3>
                <p>{st.desc}</p>
              </article>
            ))}
          </div>

          <div className="lp-callout">
            <Icon name="userCheck" size={20} />
            <span>
              Tu equipo siempre tiene el control. Cuando un cliente pide hablar con una persona, el
              agente se pausa en esa conversación y te avisa.
            </span>
          </div>
        </div>
      </section>

      {/* Características Bento Grid (#caracteristicas) */}
      <section id="caracteristicas" className="lp-section lp-section-white">
        <div className="lp-container">
          <div className="lp-section-head">
            <h2>Todo lo que necesitas para atender y vender con Saint Agente IA</h2>
            <p>
              Un agente con inteligencia artificial que conoce tu negocio y un panel para supervisar
              cada conversación y cada pedido.
            </p>
          </div>

          <div className="lp-bento">
            <article className="lp-bento-card lp-bento-navy lp-bento-hero">
              <h3>Atención multimedia y ventas sin inventar datos</h3>
              <p>
                Tu agente entiende texto, notas de voz transcritas, fotos de comprobantes y documentos
                (PDF, Word, Excel). Consulta tu catálogo real, prepara cotizaciones o pedidos y nunca
                confirma un pago sin verificación humana.
              </p>
              <div style={{ marginTop: "auto", paddingTop: "1rem" }}>
                <small style={{ color: "rgba(255,255,255,0.7)", fontWeight: 600 }}>Flujo comercial completo</small>
                <div className="lp-flow-pills">
                  {ORDER_FLOW_PILLS.map((p) => (
                    <span key={p} className="lp-flow-pill">{p}</span>
                  ))}
                </div>
              </div>
            </article>

            <article className="lp-bento-card">
              <h3>CRM, Embudos y Seguimiento</h3>
              <p>Fichas completas de clientes, tablero Kanban por etapas, tareas y seguimientos automáticos que se cancelan solos cuando el cliente responde.</p>
            </article>

            <article className="lp-bento-card">
              <h3>Control de calidad (QA) antes de publicar</h3>
              <p>Prueba cambios de tu agente en lote con casos reales, compara versiones lado a lado y restaura al instante sin afectar clientes reales.</p>
            </article>

            <article className="lp-bento-card">
              <h3>Catálogo web público y Cotizaciones PDF</h3>
              <p>Comparte un enlace público de tu catálogo en Instagram o WhatsApp, emite cotizaciones versionadas y conviértelas en pedidos trazables.</p>
            </article>

            <article className="lp-bento-card">
              <h3>Agenda, Soporte y Comentarios IG</h3>
              <p>Reserva citas sin superposición de horarios, gestiona tickets de soporte con borrador IA y responde comentarios públicos o privados de Instagram.</p>
            </article>

            <article className="lp-bento-card lp-bento-ice lp-bento-wide">
              <h3>Suite comercial todo-en-uno con analíticas auditables</h3>
              <p>
                Todo tu equipo trabaja desde computadora o celular (instalable como app) con métricas
                reales de conversión, primera respuesta y auditoría comercial semanal.
              </p>
              <div className="lp-flow-pills">
                {[
                  "Bandeja IA",
                  "CRM y Embudos",
                  "Agenda",
                  "Cotizaciones",
                  "Seguimientos",
                  "Campañas",
                  "Reglas",
                  "Calidad QA",
                  "Analíticas",
                ].map((s) => (
                  <span key={s} className="lp-flow-pill lp-flow-pill-light">{s}</span>
                ))}
              </div>
            </article>

            <article className="lp-bento-card">
              <h3>Motor de reglas visuales</h3>
              <p>Define automatizaciones CUANDO → ENTONCES con simulación previa y aprobación humana opcional para acciones sensibles.</p>
            </article>

            <article className="lp-bento-card">
              <h3>Copiloto IA y control humano total</h3>
              <p>Toma cualquier chat con un clic, genera borradores asistidos por IA y devuelve el control al agente cuando quieras.</p>
            </article>
          </div>
        </div>
      </section>

      {/* Demo interactivo del panel (#demo) */}
      <section id="demo" className="lp-section lp-section-navy">
        <div className="lp-container">
          <div className="lp-section-head">
            <h2>Así se ve tu negocio desde el panel</h2>
            <p>Pruébalo: elige un pedido, verifica su pago y márcalo como completado.</p>
          </div>

          <div className="lp-panel-mock">
            <div className="lp-panel-top">
              <strong style={{ color: "#092b68", fontFamily: "var(--font-title)" }}>Sabor de Casa · Pedidos</strong>
              <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
                <span className="pill pill-success">Conectado a WhatsApp</span>
                <span className="pill pill-ice">Dólar oficial Bs. 874,73</span>
              </div>
            </div>

            <div className="lp-panel-grid">
              <div className="lp-panel-list">
                <div className="lp-pills" style={{ justifyContent: "flex-start" }}>
                  <button type="button" className={filter === "all" ? "lp-pill-btn active" : "lp-pill-btn"} onClick={() => setFilter("all")}>
                    Todos {orders.length}
                  </button>
                  <button type="button" className={filter === "pending" ? "lp-pill-btn active" : "lp-pill-btn"} onClick={() => setFilter("pending")}>
                    Por atender {pendingCount}
                  </button>
                  <button type="button" className={filter === "done" ? "lp-pill-btn active" : "lp-pill-btn"} onClick={() => setFilter("done")}>
                    Completados {doneCount}
                  </button>
                  <button type="button" className={filter === "canceled" ? "lp-pill-btn active" : "lp-pill-btn"} onClick={() => setFilter("canceled")}>
                    Cancelados {canceledCount}
                  </button>
                </div>

                {filteredOrders.map((o) => (
                  <button
                    key={o.id}
                    type="button"
                    className={selectedOrder.id === o.id ? "lp-order-item active" : "lp-order-item"}
                    onClick={() => setSelectedOrderId(o.id)}
                  >
                    <div>
                      <strong style={{ color: "#092b68" }}>{o.id} {o.customer}</strong>
                      <div style={{ fontSize: "0.78rem", color: "#64748b" }}>{o.status} · {o.time}</div>
                    </div>
                    <strong style={{ color: "#0756d9" }}>${o.total}</strong>
                  </button>
                ))}
              </div>

              <div className="lp-panel-detail">
                <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
                  <div>
                    <h3 style={{ margin: 0, fontFamily: "var(--font-title)", color: "#092b68" }}>Pedido {selectedOrder.id}</h3>
                    <small className="muted">{selectedOrder.customer} · {selectedOrder.phone} · {selectedOrder.time}</small>
                  </div>
                  <span className={selectedOrder.status === "Completado" ? "pill pill-success" : selectedOrder.status === "Cancelado" ? "pill pill-danger" : "pill pill-ice"}>
                    {selectedOrder.status}
                  </span>
                </div>

                <div style={{ borderTop: "1px solid #e3e9f5", borderBottom: "1px solid #e3e9f5", padding: "0.75rem 0" }}>
                  {selectedOrder.items.map((it) => (
                    <div key={it.name} className="lp-order-row" style={{ fontSize: "0.9rem" }}>
                      <span>{it.qty} × {it.name} <small className="muted">({it.unit})</small></span>
                      <strong>${it.subtotal}</strong>
                    </div>
                  ))}
                  <div className="lp-order-row" style={{ marginTop: 8, fontSize: "0.98rem", color: "#092b68" }}>
                    <strong>Total ({selectedOrder.paymentMethod})</strong>
                    <strong>${selectedOrder.total}</strong>
                  </div>
                </div>

                {!selectedOrder.verified && selectedOrder.status !== "Cancelado" && (
                  <div style={{ padding: "0.7rem 0.9rem", borderRadius: 10, background: "#fffbeb", border: "1px solid #fde68a", fontSize: "0.84rem", color: "#92400e" }}>
                    <strong>Pago sin verificar:</strong> comprueba que recibiste el pago antes de confirmarlo.
                  </div>
                )}

                <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
                  {!selectedOrder.verified && selectedOrder.status !== "Cancelado" && (
                    <button
                      type="button"
                      className="lp-btn lp-btn-primary"
                      onClick={() => updateOrder(selectedOrder.id, { verified: true, status: "Confirmado" })}
                    >
                      Verificar pago
                    </button>
                  )}
                  {selectedOrder.status !== "Completado" && selectedOrder.status !== "Cancelado" && (
                    <button
                      type="button"
                      className="lp-btn lp-btn-secondary"
                      onClick={() => updateOrder(selectedOrder.id, { verified: true, status: "Completado" })}
                    >
                      Marcar completado
                    </button>
                  )}
                  {selectedOrder.status !== "Cancelado" && (
                    <button
                      type="button"
                      className="lp-btn lp-btn-secondary"
                      onClick={() => updateOrder(selectedOrder.id, { status: "Cancelado" })}
                    >
                      Cancelar pedido
                    </button>
                  )}
                </div>
              </div>
            </div>
          </div>

          <div style={{ marginTop: "1rem", display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
            <small style={{ color: "rgba(255,255,255,0.72)" }}>Demostración con datos de ejemplo.</small>
            <button
              type="button"
              className="lp-ctrl-btn"
              onClick={() => {
                setOrders(INITIAL_DEMO_ORDERS);
                setSelectedOrderId(INITIAL_DEMO_ORDERS[0].id);
                setFilter("all");
              }}
            >
              Restablecer datos de ejemplo
            </button>
          </div>
        </div>
      </section>

      {/* Casos de uso (#casos) */}
      <section id="casos" className="lp-section">
        <div className="lp-container">
          <div className="lp-section-head">
            <h2>Pensado para cualquier negocio que venda o atienda por WhatsApp</h2>
            <p>Empezamos con restaurantes y se adapta a tiendas, servicios y empresas que reciben consultas.</p>
          </div>

          <div className="lp-cases-grid">
            <div className="lp-case-tabs" role="tablist" aria-label="Tipos de negocio">
              {USE_CASES.map((c) => (
                <button
                  key={c.id}
                  type="button"
                  role="tab"
                  aria-selected={activeCase.id === c.id}
                  className={activeCase.id === c.id ? "lp-case-tab active" : "lp-case-tab"}
                  onClick={() => setActiveCaseId(c.id)}
                >
                  <Icon name={c.icon} size={18} />
                  <span>{c.label}</span>
                </button>
              ))}
            </div>

            <div className="lp-case-card">
              <div>
                <h3 style={{ margin: "0 0 0.65rem", fontFamily: "var(--font-title)", color: "#092b68" }}>{activeCase.label}</h3>
                <p style={{ margin: "0 0 1rem", color: "#64748b", lineHeight: 1.6 }}>{activeCase.desc}</p>
                <ul style={{ margin: 0, paddingLeft: "1.1rem", display: "flex", flexDirection: "column", gap: "0.45rem", color: "#111b33", fontSize: "0.92rem" }}>
                  {activeCase.bullets.map((b) => (
                    <li key={b}>{b}</li>
                  ))}
                </ul>
                {activeCase.note && (
                  <p style={{ margin: "0.9rem 0 0", fontSize: "0.82rem", color: "#64748b" }}>{activeCase.note}</p>
                )}
              </div>

              <div className="lp-case-chat">
                <small className="muted" style={{ fontWeight: 600 }}>Ejemplo ilustrativo</small>
                <div className="lp-chat-msg lp-chat-client">{activeCase.q}</div>
                <div className="lp-chat-msg lp-chat-agent">{activeCase.a}</div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Plan / Contacto (#contacto) */}
      <section id="contacto" className="lp-section lp-section-white">
        <div className="lp-container" style={{ textAlign: "center" }}>
          <div className="lp-section-head" style={{ textAlign: "center" }}>
            <h2>Planes claros para tu negocio</h2>
            <p style={{ marginInline: "auto" }}>
              Elige el plan según los canales y el volumen que necesitas. Ahorra 20% con facturación anual.
            </p>
          </div>

          <div className="lp-pills lp-billing-toggle" role="tablist" aria-label="Ciclo de facturación">
            <button
              type="button"
              role="tab"
              aria-selected={billingCycle === "monthly"}
              className={`lp-pill-btn${billingCycle === "monthly" ? " active" : ""}`}
              onClick={() => setBillingCycle("monthly")}
            >
              Mensual
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={billingCycle === "annual"}
              className={`lp-pill-btn${billingCycle === "annual" ? " active" : ""}`}
              onClick={() => setBillingCycle("annual")}
            >
              Anual
              <span className="lp-save-pill">-20%</span>
            </button>
          </div>

          <div className="lp-pricing-grid">
            {PRICING_PLANS.map((plan) => {
              const isAnnual = billingCycle === "annual";
              const displayPrice = isAnnual ? plan.annualMonthlyPrice : plan.monthlyPrice;
              const waText = isAnnual
                ? `Hola, me interesa el ${plan.name} en modalidad anual ($${plan.annualTotal}/año) de Sainti.`
                : `Hola, me interesa el ${plan.name} en modalidad mensual ($${plan.monthlyPrice}/mes) de Sainti.`;
              const waHref = `https://wa.me/584124053593?text=${encodeURIComponent(waText)}`;

              return (
                <article
                  key={plan.id}
                  className={`lp-pricing-card${plan.featured ? " featured" : ""}`}
                >
                  <div>
                    <div className="lp-pricing-top">
                      <h3>{plan.name}</h3>
                      {plan.badge && <span className="lp-pricing-badge">{plan.badge}</span>}
                    </div>
                    <p className="lp-pricing-tagline" style={{ marginTop: "0.45rem" }}>
                      {plan.tagline}
                    </p>
                    <div className="lp-flow-pills" style={{ marginTop: "0.85rem" }}>
                      {plan.channels.map((channel) => (
                        <span key={channel} className="lp-flow-pill lp-flow-pill-light">
                          {channel}
                        </span>
                      ))}
                    </div>
                  </div>

                  <div className="lp-pricing-price-block">
                    <div className="lp-pricing-price-row">
                      {isAnnual && <span className="lp-pricing-strike">${plan.monthlyPrice}</span>}
                      <span className="lp-pricing-amount">${displayPrice}</span>
                      <span className="lp-pricing-period">/mes</span>
                    </div>
                    <p className="lp-pricing-billing-note">
                      {isAnnual ? (
                        <>
                          Facturado ${plan.annualTotal.toLocaleString("en-US")}/año ·{" "}
                          <span className="lp-pricing-savings">Ahorras ${plan.annualSavings}/año</span>
                        </>
                      ) : (
                        "Facturación mensual · Cambia a anual y ahorra 20%"
                      )}
                    </p>
                  </div>

                  <ul className="lp-pricing-features">
                    {plan.features.map((feat) => (
                      <li key={feat}>
                        <span className="lp-check-badge">
                          <Icon name="check" size={12} />
                        </span>
                        <span>{feat}</span>
                      </li>
                    ))}
                  </ul>

                  <div className="lp-pricing-footer">
                    <a
                      href={waHref}
                      target="_blank"
                      rel="noreferrer"
                      className={`lp-btn ${plan.featured ? "lp-btn-primary" : "lp-btn-secondary"} lp-btn-lg`}
                      style={{ width: "100%" }}
                    >
                      {plan.ctaLabel}
                    </a>
                  </div>
                </article>
              );
            })}
          </div>

          <div className="row" style={{ justifyContent: "center", gap: 12, flexWrap: "wrap" }}>
            <Link to="/registro" className="lp-btn lp-btn-secondary lp-btn-lg">
              Crear cuenta gratis
            </Link>
          </div>
        </div>
      </section>

      {/* Preguntas frecuentes (#preguntas) */}
      <section id="preguntas" className="lp-section">
        <div className="lp-container lp-faq-grid">
          <div className="lp-section-head" style={{ marginBottom: 0 }}>
            <h2>Preguntas frecuentes</h2>
            <p>Lo que suelen preguntar los negocios antes de empezar.</p>
          </div>

          <div className="lp-faq-list">
            {FAQ_ITEMS.map((item, idx) => {
              const isOpen = openFaq === idx;
              return (
                <div key={item.q} className="lp-faq-item">
                  <button
                    type="button"
                    className="lp-faq-btn"
                    aria-expanded={isOpen}
                    onClick={() => setOpenFaq(isOpen ? -1 : idx)}
                  >
                    <span>{item.q}</span>
                    <Icon name={isOpen ? "chevronDown" : "chevronRight"} size={18} />
                  </button>
                  {isOpen && <p className="lp-faq-ans">{item.a}</p>}
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* CTA Final */}
      <section className="lp-section lp-section-white" style={{ paddingTop: "2rem" }}>
        <div className="lp-container">
          <div className="lp-cta-banner">
            <img
              src="/favicon.png"
              alt="Saint"
              width={52}
              height={52}
              style={{ background: "#ffffff", borderRadius: 999, padding: 6, objectFit: "contain" }}
            />
            <h2>Deja que Sainti trabaje contigo</h2>
            <p>Automatiza la atención y los pedidos de tu negocio desde el primer día.</p>
            <div className="row" style={{ gap: 12, flexWrap: "wrap", justifyContent: "center", marginTop: 6 }}>
              <Link to="/registro" className="lp-btn lp-btn-white lp-btn-lg">
                Crear mi cuenta
              </Link>
              <a href="#demo" className="lp-btn lp-btn-secondary lp-btn-lg" style={{ background: "rgba(255,255,255,0.14)", color: "#ffffff", borderColor: "rgba(255,255,255,0.3)" }}>
                Ver la demostración
              </a>
            </div>
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="lp-footer">
        <div className="lp-container">
          <div className="lp-footer-grid">
            <div>
              <Logo width={108} />
              <p style={{ marginTop: "0.85rem", color: "#64748b", fontSize: "0.9rem", maxWidth: "22rem", lineHeight: 1.55 }}>
                Agente con inteligencia artificial que atiende a tus clientes y toma los pedidos de
                tu negocio por WhatsApp.
              </p>
            </div>

            <div>
              <h4>Explorar</h4>
              <ul>
                <li><a href="#inicio">Inicio</a></li>
                <li><a href="#como-funciona">Cómo funciona</a></li>
                <li><a href="#caracteristicas">Características</a></li>
                <li><a href="#contacto">Contacto</a></li>
                <li><a href="#preguntas">Preguntas frecuentes</a></li>
              </ul>
            </div>

            <div>
              <h4>Empieza</h4>
              <ul>
                <li><Link to="/registro">Crear cuenta</Link></li>
                <li><Link to="/iniciar-sesion">Iniciar sesión</Link></li>
                <li><a href="#demo">Ver la demostración</a></li>
              </ul>
            </div>
          </div>

          <div className="lp-footer-bottom">
            <span>© 2026 Saint Agente IA. Desarrollado por Rekreuz.</span>
            <span>WhatsApp es una marca de su respectivo titular.</span>
          </div>
        </div>
      </footer>
    </div>
  );
                  }
