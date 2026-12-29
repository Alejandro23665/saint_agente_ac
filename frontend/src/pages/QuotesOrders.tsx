import { FormEvent, useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { CatalogItem, catalogApi } from "../api/catalog";
import { ApiError } from "../api/client";
import {
  ORDER_STATUS_LABELS,
  OrderStatus,
  QUOTE_STATUS_LABELS,
  Quote,
  QuoteDetail,
  QuoteItemInput,
  QuoteStatus,
  SalesOrder,
  commerceApi,
} from "../api/commerce";
import { CustomerCard, crmApi } from "../api/crm";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { Modal } from "../components/Modal";
import { useToast } from "../components/Toast";
import { dateTime } from "../lib/format";
import "./commerce.css";

interface Props {
  initialTab?: "quotes" | "orders";
}

export function QuotesOrders({ initialTab = "quotes" }: Props) {
  const toast = useToast();
  const [tab, setTab] = useState<"quotes" | "orders">(initialTab);
  const [quoteStatus, setQuoteStatus] = useState<QuoteStatus | "">("");
  const [orderStatus, setOrderStatus] = useState<OrderStatus | "">("");
  const [quotes, setQuotes] = useState<Quote[]>([]);
  const [orders, setOrders] = useState<SalesOrder[]>([]);
  const [customers, setCustomers] = useState<CustomerCard[]>([]);
  const [catalog, setCatalog] = useState<CatalogItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Modal nueva cotización
  const [newOpen, setNewOpen] = useState(false);
  const [contactId, setContactId] = useState("");
  const [title, setTitle] = useState("");
  const [currency, setCurrency] = useState("USD");
  const [taxRate, setTaxRate] = useState("0");
  const [discount, setDiscount] = useState("0");
  const [validUntil, setValidUntil] = useState("");
  const [notes, setNotes] = useState("");
  const [requiresApproval, setRequiresApproval] = useState(true);
  const [lines, setLines] = useState<QuoteItemInput[]>([
    { catalog_item_id: null, name: "", quantity: "1", unit_price: "0", discount_amount: "0" },
  ]);
  const [saving, setSaving] = useState(false);

  // Detalle / Vista imprimible
  const [detail, setDetail] = useState<QuoteDetail | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [q, o, cPage, cat] = await Promise.all([
        commerceApi.listQuotes({ status: quoteStatus }),
        commerceApi.listOrders({ status: orderStatus }),
        crmApi.list({}).catch(() => ({ items: [] as CustomerCard[] })),
        catalogApi.list().catch(() => [] as CatalogItem[]),
      ]);
      setQuotes(q);
      setOrders(o);
      setCustomers(cPage.items ?? []);
      setCatalog(cat);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "No pudimos cargar cotizaciones y pedidos");
    } finally {
      setLoading(false);
    }
  }, [quoteStatus, orderStatus]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  function openNewQuote() {
    setContactId(customers[0]?.id ?? "");
    setTitle("");
    setCurrency("USD");
    setTaxRate("0");
    setDiscount("0");
    setValidUntil("");
    setNotes("");
    setRequiresApproval(true);
    setLines([{ catalog_item_id: null, name: "", quantity: "1", unit_price: "0" }]);
    setNewOpen(true);
  }

  function pickCatalogItem(idx: number, catId: string) {
    const found = catalog.find((c) => c.id === catId);
    setLines((prev) =>
      prev.map((line, i) =>
        i !== idx
          ? line
          : found
            ? {
                ...line,
                catalog_item_id: found.id,
                name: found.name,
                unit_price: found.price != null ? String(found.price) : line.unit_price,
              }
            : { ...line, catalog_item_id: null },
      ),
    );
  }

  async function handleCreateQuote(e: FormEvent) {
    e.preventDefault();
    if (!contactId) {
      toast.show("Selecciona un cliente");
      return;
    }
    setSaving(true);
    try {
      await commerceApi.createQuote({
        contact_id: contactId,
        title: title.trim(),
        currency: currency.trim().toUpperCase(),
        tax_rate: taxRate || "0",
        discount_amount: discount || "0",
        valid_until: validUntil || null,
        notes: notes.trim() || null,
        requires_human_approval: requiresApproval,
        items: lines.map((l) => ({
          catalog_item_id: l.catalog_item_id || null,
          name: l.name?.trim() || null,
          quantity: l.quantity || "1",
          unit_price: l.unit_price ?? "0",
          discount_amount: l.discount_amount || "0",
        })),
      });
      toast.show("Cotización creada en borrador");
      setNewOpen(false);
      await loadAll();
    } catch (err) {
      toast.show(err instanceof ApiError ? err.message : "No pudimos crear la cotización");
    } finally {
      setSaving(false);
    }
  }

  async function openQuoteDetail(id: string) {
    try {
      setDetail(await commerceApi.getQuote(id));
    } catch (err) {
      toast.show(err instanceof ApiError ? err.message : "No pudimos abrir la cotización");
    }
  }

  async function runQuoteOp(op: () => Promise<unknown>, okMsg: string) {
    try {
      await op();
      toast.show(okMsg);
      await loadAll();
      if (detail) {
        setDetail(await commerceApi.getQuote(detail.id));
      }
    } catch (err) {
      toast.show(err instanceof ApiError ? err.message : "No pudimos actualizar la cotización");
    }
  }

  async function handleConvert(quote: Quote) {
    try {
      const order = await commerceApi.convertToOrder(quote.id);
      toast.show(`Pedido ${order.order_number} creado`);
      setTab("orders");
      await loadAll();
    } catch (err) {
      toast.show(err instanceof ApiError ? err.message : "No pudimos convertir en pedido");
    }
  }

  async function handleOrderStatus(order: SalesOrder, status: OrderStatus) {
    try {
      await commerceApi.updateOrder(order.id, { status });
      toast.show(`Pedido ${order.order_number} actualizado`);
      await loadAll();
    } catch (err) {
      toast.show(err instanceof ApiError ? err.message : "No pudimos actualizar el pedido");
    }
  }

  return (
    <main className="co-page">
      <header className="co-header">
        <div>
          <h1>Cotizaciones y pedidos</h1>
          <p>
            Genera propuestas versionadas desde tu catálogo y conviértelas en pedidos operativos
            manteniendo el vínculo con el cliente y la oportunidad.
          </p>
        </div>
        <Button onClick={openNewQuote}>Nueva cotización</Button>
      </header>

      {error && (
        <Alert kind="error" title="Error al cargar">
          {error}
        </Alert>
      )}

      <div className="co-tabs" role="tablist">
        <button
          role="tab"
          aria-selected={tab === "quotes"}
          className={`co-tab ${tab === "quotes" ? "active" : ""}`}
          onClick={() => setTab("quotes")}
        >
          Cotizaciones ({quotes.length})
        </button>
        <button
          role="tab"
          aria-selected={tab === "orders"}
          className={`co-tab ${tab === "orders" ? "active" : ""}`}
          onClick={() => setTab("orders")}
        >
          Pedidos ({orders.length})
        </button>
      </div>

      {tab === "quotes" ? (
        <>
          <div>
            <select
              aria-label="Filtrar cotizaciones por estado"
              value={quoteStatus}
              onChange={(e) => setQuoteStatus(e.target.value as QuoteStatus | "")}
              style={{
                padding: "7px 12px",
                borderRadius: 8,
                border: "1px solid var(--border)",
                background: "var(--surface)",
                color: "var(--text)",
              }}
            >
              <option value="">Todos los estados</option>
              <option value="draft">Borrador</option>
              <option value="sent">Enviada</option>
              <option value="accepted">Aceptada</option>
              <option value="rejected">Rechazada</option>
              <option value="expired">Vencida</option>
              <option value="cancelled">Cancelada</option>
            </select>
          </div>

          {loading ? (
            <div className="co-empty">Cargando cotizaciones...</div>
          ) : quotes.length === 0 ? (
            <div className="co-empty">
              Aún no hay cotizaciones registradas. Crea la primera propuesta comercial.
            </div>
          ) : (
            <div className="co-list">
              {quotes.map((q) => (
                <article key={q.id} className="co-card">
                  <div className="co-card-top">
                    <div className="co-title">
                      <strong>
                        {q.quote_number} · {q.title}
                      </strong>
                      <span className={`co-pill co-pill--${q.status}`}>
                        {QUOTE_STATUS_LABELS[q.status]}
                      </span>
                      <span className="co-pill">v{q.version}</span>
                      {q.source === "agent" && <span className="co-pill">Borrador IA</span>}
                    </div>
                    <div className="co-actions">
                      <Button variant="secondary" onClick={() => void openQuoteDetail(q.id)}>
                        Ver / Imprimir
                      </Button>
                      {q.status === "draft" && q.requires_human_approval && !q.approved_at && (
                        <Button
                          variant="secondary"
                          onClick={() =>
                            void runQuoteOp(
                              () => commerceApi.approveQuote(q.id),
                              "Cotización aprobada",
                            )
                          }
                        >
                          Aprobar
                        </Button>
                      )}
                      {q.status === "draft" && (
                        <Button
                          onClick={() =>
                            void runQuoteOp(
                              () => commerceApi.changeQuoteStatus(q.id, "sent"),
                              "Cotización marcada como enviada",
                            )
                          }
                        >
                          Emitir
                        </Button>
                      )}
                      {(q.status === "draft" || q.status === "sent") && (
                        <Button
                          variant="secondary"
                          onClick={() =>
                            void runQuoteOp(
                              () => commerceApi.changeQuoteStatus(q.id, "accepted"),
                              "Cotización aceptada",
                            )
                          }
                        >
                          Aceptar
                        </Button>
                      )}
                      {q.status === "accepted" && !q.order_id && (
                        <Button onClick={() => void handleConvert(q)}>Convertir en pedido</Button>
                      )}
                    </div>
                  </div>
                  <div className="co-meta">
                    <span>
                      Cliente: <Link to={`/clientes/${q.contact_id}`}>{q.contact_name}</Link>
                    </span>
                    <span>
                      Total:{" "}
                      <strong>
                        {q.currency} {q.total}
                      </strong>
                    </span>
                    {q.valid_until && <span>Vigencia: {q.valid_until}</span>}
                    {q.opportunity_title && <span>Oportunidad: {q.opportunity_title}</span>}
                    <span>Actualizada: {dateTime(q.updated_at)}</span>
                  </div>
                </article>
              ))}
            </div>
          )}
        </>
      ) : (
        <>
          <div>
            <select
              aria-label="Filtrar pedidos por estado"
              value={orderStatus}
              onChange={(e) => setOrderStatus(e.target.value as OrderStatus | "")}
              style={{
                padding: "7px 12px",
                borderRadius: 8,
                border: "1px solid var(--border)",
                background: "var(--surface)",
                color: "var(--text)",
              }}
            >
              <option value="">Todos los estados</option>
              <option value="pending">Pendiente</option>
              <option value="confirmed">Confirmado</option>
              <option value="in_progress">En preparación</option>
              <option value="ready">Listo</option>
              <option value="delivered">Entregado</option>
              <option value="cancelled">Cancelado</option>
            </select>
          </div>

          {loading ? (
            <div className="co-empty">Cargando pedidos...</div>
          ) : orders.length === 0 ? (
            <div className="co-empty">
              Aún no hay pedidos. Acepta una cotización y conviértela en pedido para gestionarla
              aquí.
            </div>
          ) : (
            <div className="co-list">
              {orders.map((o) => (
                <article key={o.id} className="co-card">
                  <div className="co-card-top">
                    <div className="co-title">
                      <strong>{o.order_number}</strong>
                      <span className={`co-pill co-pill--${o.status}`}>
                        {ORDER_STATUS_LABELS[o.status]}
                      </span>
                      {o.quote_number && <span className="co-pill">De {o.quote_number}</span>}
                      <span className="co-pill">
                        {o.payment_confirmed ? "Pago verificado" : "Pago sin confirmar"}
                      </span>
                    </div>
                    <select
                      aria-label={`Estado del pedido ${o.order_number}`}
                      value={o.status}
                      onChange={(e) => void handleOrderStatus(o, e.target.value as OrderStatus)}
                      style={{
                        padding: "6px 10px",
                        borderRadius: 8,
                        border: "1px solid var(--border)",
                        background: "var(--bg)",
                        color: "var(--text)",
                      }}
                    >
                      {(Object.keys(ORDER_STATUS_LABELS) as OrderStatus[]).map((st) => (
                        <option key={st} value={st}>
                          {ORDER_STATUS_LABELS[st]}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="co-meta">
                    <span>
                      Cliente: <Link to={`/clientes/${o.contact_id}`}>{o.contact_name}</Link>
                    </span>
                    <span>
                      Total:{" "}
                      <strong>
                        {o.currency} {o.total}
                      </strong>
                    </span>
                    <span>Ítems: {o.items_snapshot.length}</span>
                    {o.operational_notes && <span>Notas: {o.operational_notes}</span>}
                  </div>
                </article>
              ))}
            </div>
          )}
        </>
      )}

      {newOpen && (
        <Modal title="Nueva cotización" onClose={() => setNewOpen(false)}>
          <form
            onSubmit={handleCreateQuote}
            style={{ display: "flex", flexDirection: "column", gap: 12 }}
          >
            <div className="co-grid">
              <div className="co-field">
                <label htmlFor="q-contact">Cliente</label>
                <select
                  id="q-contact"
                  required
                  value={contactId}
                  onChange={(e) => setContactId(e.target.value)}
                >
                  <option value="">Selecciona un cliente</option>
                  {customers.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name || c.phone || c.id}
                    </option>
                  ))}
                </select>
              </div>
              <div className="co-field">
                <label htmlFor="q-title">Título de la propuesta</label>
                <input
                  id="q-title"
                  required
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="Cotización equipos de oficina"
                />
              </div>
            </div>

            <div className="co-grid">
              <div className="co-field">
                <label htmlFor="q-currency">Moneda</label>
                <input
                  id="q-currency"
                  maxLength={3}
                  value={currency}
                  onChange={(e) => setCurrency(e.target.value.toUpperCase())}
                />
              </div>
              <div className="co-field">
                <label htmlFor="q-tax">Impuesto (%)</label>
                <input
                  id="q-tax"
                  type="number"
                  min={0}
                  max={100}
                  step="0.01"
                  value={taxRate}
                  onChange={(e) => setTaxRate(e.target.value)}
                />
              </div>
              <div className="co-field">
                <label htmlFor="q-discount">Descuento general</label>
                <input
                  id="q-discount"
                  type="number"
                  min={0}
                  step="0.01"
                  value={discount}
                  onChange={(e) => setDiscount(e.target.value)}
                />
              </div>
              <div className="co-field">
                <label htmlFor="q-valid">Válida hasta</label>
                <input
                  id="q-valid"
                  type="date"
                  value={validUntil}
                  onChange={(e) => setValidUntil(e.target.value)}
                />
              </div>
            </div>

            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              <strong>Líneas de la cotización</strong>
              {lines.map((line, idx) => (
                <div key={idx} className="co-line-row">
                  <div className="co-field">
                    <label>Producto / Servicio</label>
                    {catalog.length > 0 && (
                      <select
                        value={line.catalog_item_id ?? ""}
                        onChange={(e) => pickCatalogItem(idx, e.target.value)}
                      >
                        <option value="">Personalizado</option>
                        {catalog.map((c) => (
                          <option key={c.id} value={c.id}>
                            {c.name} {c.price != null ? `(${c.price})` : ""}
                          </option>
                        ))}
                      </select>
                    )}
                    <input
                      required
                      placeholder="Nombre del ítem"
                      value={line.name ?? ""}
                      onChange={(e) =>
                        setLines((prev) =>
                          prev.map((l, i) => (i === idx ? { ...l, name: e.target.value } : l)),
                        )
                      }
                    />
                  </div>
                  <div className="co-field">
                    <label>Cantidad</label>
                    <input
                      type="number"
                      min="0.01"
                      step="0.01"
                      required
                      value={line.quantity}
                      onChange={(e) =>
                        setLines((prev) =>
                          prev.map((l, i) => (i === idx ? { ...l, quantity: e.target.value } : l)),
                        )
                      }
                    />
                  </div>
                  <div className="co-field">
                    <label>Precio unit.</label>
                    <input
                      type="number"
                      min="0"
                      step="0.01"
                      required
                      value={line.unit_price ?? "0"}
                      onChange={(e) =>
                        setLines((prev) =>
                          prev.map((l, i) => (i === idx ? { ...l, unit_price: e.target.value } : l)),
                        )
                      }
                    />
                  </div>
                  {lines.length > 1 && (
                    <Button
                      type="button"
                      variant="ghost"
                      onClick={() => setLines((prev) => prev.filter((_, i) => i !== idx))}
                    >
                      Quitar
                    </Button>
                  )}
                </div>
              ))}
              <div>
                <Button
                  type="button"
                  variant="secondary"
                  onClick={() =>
                    setLines((prev) => [
                      ...prev,
                      { catalog_item_id: null, name: "", quantity: "1", unit_price: "0" },
                    ])
                  }
                >
                  + Añadir línea
                </Button>
              </div>
            </div>

            <div className="co-field">
              <label htmlFor="q-notes">Notas (opcional)</label>
              <textarea
                id="q-notes"
                rows={2}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
              />
            </div>

            <label style={{ display: "flex", gap: 8, alignItems: "center", fontSize: "0.88rem" }}>
              <input
                type="checkbox"
                checked={requiresApproval}
                onChange={(e) => setRequiresApproval(e.target.checked)}
              />
              Requerir aprobación humana antes de emitir/enviar
            </label>

            <div className="co-actions" style={{ justifyContent: "flex-end" }}>
              <Button type="button" variant="secondary" onClick={() => setNewOpen(false)}>
                Cancelar
              </Button>
              <Button type="submit" disabled={saving}>
                {saving ? "Guardando..." : "Crear cotización"}
              </Button>
            </div>
          </form>
        </Modal>
      )}

      {detail && (
        <Modal
          title={`${detail.quote_number} · Versión ${detail.version}`}
          onClose={() => setDetail(null)}
        >
          <div className="co-printable" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
              <div>
                <h2 style={{ margin: 0 }}>{detail.tenant_name}</h2>
                <div style={{ color: "var(--muted)", fontSize: "0.88rem" }}>
                  Cotización {detail.quote_number} (v{detail.version}) ·{" "}
                  {QUOTE_STATUS_LABELS[detail.status]}
                </div>
              </div>
              <div style={{ textAlign: "right", fontSize: "0.88rem" }}>
                <strong>Cliente: {detail.contact_name}</strong>
                {detail.contact_phone && <div>{detail.contact_phone}</div>}
                {detail.valid_until && <div>Válida hasta: {detail.valid_until}</div>}
              </div>
            </div>

            <table className="co-table">
              <thead>
                <tr>
                  <th>Ítem</th>
                  <th>Cant.</th>
                  <th>Precio unit.</th>
                  <th>Total</th>
                </tr>
              </thead>
              <tbody>
                {detail.items.map((item) => (
                  <tr key={item.id}>
                    <td>{item.name}</td>
                    <td>{item.quantity}</td>
                    <td>
                      {detail.currency} {item.unit_price}
                    </td>
                    <td>
                      {detail.currency} {item.line_total}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>

            <div style={{ textAlign: "right", fontSize: "0.92rem" }}>
              <div>
                Subtotal: {detail.currency} {detail.subtotal}
              </div>
              {Number(detail.discount_amount) > 0 && (
                <div>
                  Descuento: -{detail.currency} {detail.discount_amount}
                </div>
              )}
              {Number(detail.tax_amount) > 0 && (
                <div>
                  Impuesto ({detail.tax_rate}%): {detail.currency} {detail.tax_amount}
                </div>
              )}
              <div style={{ fontSize: "1.1rem", marginTop: 4 }}>
                <strong>
                  Total: {detail.currency} {detail.total}
                </strong>
              </div>
            </div>

            <div className="co-disclaimer">{detail.disclaimer}</div>

            <div className="co-actions co-no-print" style={{ justifyContent: "flex-end" }}>
              <Button variant="secondary" onClick={() => window.print()}>
                Imprimir / Guardar PDF
              </Button>
              <Button onClick={() => setDetail(null)}>Cerrar</Button>
            </div>
          </div>
        </Modal>
      )}
    </main>
  );
}
