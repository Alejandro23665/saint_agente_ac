/**
 * Constructor conversacional de Catálogo (/agente/catalogo/crear).
 *
 * Permite agregar productos o servicios uno a uno, pegar una lista completa
 * en texto plano y revisar/gestionar el catálogo guardado en /catalog.
 */
import { useEffect, useRef, useState } from "react";
import type { FormEvent, KeyboardEvent } from "react";
import { Link } from "react-router-dom";

import { makeCatalogApi } from "../api/catalog";
import { profileLink, useProfileApi, useProfileId } from "../api/profileScope";
import type { CatalogItem, CatalogItemIn, CatalogItemType } from "../api/catalog";
import { Button } from "../components/Button";
import { Spinner } from "../components/Feedback";
import { Icon } from "../components/Icon";
import type { IconName } from "../components/Icon";
import { Modal } from "../components/Modal";
import { useToast } from "../components/Toast";
import { errorText } from "../lib/useResource";
import "./saint.css";

type BuilderStep =
  | "menu"
  | "name"
  | "type"
  | "price"
  | "category"
  | "description"
  | "confirm_one"
  | "bulk_input"
  | "confirm_bulk";

interface QuickOption {
  id: string;
  label: string;
  value: string;
  icon?: IconName;
}

interface ChatMessage {
  id: string;
  sender: "bot" | "user";
  text: string;
  time: string;
  options?: QuickOption[];
}

interface ItemDraft {
  name: string;
  item_type: CatalogItemType;
  price: number | null;
  category: string | null;
  description: string | null;
}

const EMPTY_DRAFT: ItemDraft = {
  name: "",
  item_type: "product",
  price: null,
  category: null,
  description: null,
};

function formatTime(): string {
  return new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function formatPrice(price: number | null, currency = "USD"): string {
  if (price === null || Number.isNaN(price)) return "Precio a consultar";
  return `$${price.toFixed(2)} ${currency}`;
}

export function parseBulkCatalogLines(text: string): CatalogItemIn[] {
  const lines = text.split(/\r?\n/);
  const items: CatalogItemIn[] = [];

  for (const rawLine of lines) {
    const cleanedLine = rawLine.trim().replace(/^(?:[-*•]+|\d+[.)])\s*/, "").trim();
    if (!cleanedLine) continue;

    let name = cleanedLine;
    let price: number | null = null;

    const currencyMatch = cleanedLine.match(
      /^(.*?)\s*(?:[-:|—–]\s*)?(?:(?:USD|US\$|\$)\s*(\d+(?:[.,]\d{1,2})?)|(\d+(?:[.,]\d{1,2})?)\s*(?:USD|US\$|\$))\s*$/i,
    );
    const sepMatch = !currencyMatch
      ? cleanedLine.match(/^(.*?)\s*[-:|—–]\s*(\d+(?:[.,]\d{1,2})?)\s*$/)
      : null;

    if (currencyMatch) {
      name = currencyMatch[1];
      const numStr = (currencyMatch[2] || currencyMatch[3] || "").replace(",", ".");
      const parsed = Number(numStr);
      if (Number.isFinite(parsed) && parsed >= 0) {
        price = Math.round(parsed * 100) / 100;
      }
    } else if (sepMatch) {
      name = sepMatch[1];
      const parsed = Number(sepMatch[2].replace(",", "."));
      if (Number.isFinite(parsed) && parsed >= 0) {
        price = Math.round(parsed * 100) / 100;
      }
    }

    name = name.replace(/[\s\-:|—–]+$/, "").trim();
    if (!name) continue;

    items.push({
      name: name.slice(0, 160),
      item_type: "product",
      price,
      currency: "USD",
      is_active: true,
    });
  }

  return items.slice(0, 100);
}

function parseSinglePrice(raw: string): { ok: true; price: number | null } | { ok: false } {
  const trimmed = raw.trim();
  if (raw === "__NO_PRICE__" || /^(sin precio|consultar|a consultar|ninguno)$/i.test(trimmed)) {
    return { ok: true, price: null };
  }
  const normalized = trimmed
    .replace(/USD|US\$|\$/gi, "")
    .replace(/,/g, ".")
    .trim();
  if (!normalized) return { ok: false };
  const num = Number(normalized);
  if (!Number.isFinite(num) || num < 0) return { ok: false };
  return { ok: true, price: Math.round(num * 100) / 100 };
}

function SaintAvatar({ size }: { size: "lg" | "sm" }) {
  return (
    <span className={`Saint-avatar Saint-avatar-${size}`} aria-hidden="true">
      <img src="/favicon.png" alt="" />
      {size === "lg" && <span className="Saint-online-badge" />}
    </span>
  );
}

export function CatalogChatBuilder() {
  const profileId = useProfileId();
  const catalogApi = useProfileApi(makeCatalogApi);
  const toast = useToast();

  const [items, setItems] = useState<CatalogItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [step, setStep] = useState<BuilderStep>("menu");
  const [draft, setDraft] = useState<ItemDraft>(EMPTY_DRAFT);
  const [bulkDraft, setBulkDraft] = useState<CatalogItemIn[]>([]);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [typing, setTyping] = useState(false);
  const [saving, setSaving] = useState(false);

  const [catalogOpen, setCatalogOpen] = useState(false);
  const [busyItemId, setBusyItemId] = useState<string | null>(null);

  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  function menuOptions(): QuickOption[] {
    return [
      { id: "m-one", label: "Agregar producto uno a uno", value: "__ONE_BY_ONE__", icon: "plus" },
      { id: "m-bulk", label: "Pegar lista de productos", value: "__BULK__", icon: "fileText" },
      { id: "m-view", label: "Ver mi catálogo", value: "__VIEW_CATALOG__", icon: "package" },
    ];
  }

  useEffect(() => {
    let alive = true;
    setLoading(true);
    catalogApi
      .list()
      .then((list) => {
        if (!alive) return;
        setItems(list);
        const t = formatTime();
        setMessages([
          {
            id: "c-1",
            sender: "bot",
            text:
              list.length > 0
                ? `¡Hola! Tienes ${list.length} ${list.length === 1 ? "producto" : "productos"} en tu catálogo. ¿Quieres agregar más uno a uno o pegar una lista completa?`
                : "¡Hola! Vamos a armar el catálogo de tu negocio para que tu agente responda con precios y productos exactos.",
            options: menuOptions(),
            time: t,
          },
        ]);
      })
      .catch((err) => alive && setLoadError(errorText(err)))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, typing]);

  function replyAsBot(text: string, options?: QuickOption[], delayMs = 280) {
    setTyping(true);
    window.setTimeout(() => {
      setTyping(false);
      setMessages((prev) => [
        ...prev,
        { id: `b-${Date.now()}-${Math.random()}`, sender: "bot", text, options, time: formatTime() },
      ]);
      inputRef.current?.focus();
    }, delayMs);
  }

  function showOnePreview(next: ItemDraft) {
    setStep("confirm_one");
    const lines = [
      "Así quedará guardado en tu catálogo:",
      `• Nombre: ${next.name}`,
      `• Tipo: ${next.item_type === "service" ? "Servicio" : "Producto"}`,
      `• Precio: ${formatPrice(next.price)}`,
      next.category ? `• Categoría: ${next.category}` : null,
      next.description ? `• Descripción: ${next.description}` : null,
      "\n¿Lo guardamos?",
    ]
      .filter(Boolean)
      .join("\n");
    replyAsBot(lines, [
      { id: "save-one", label: "Sí, guardar producto", value: "__SAVE_ONE__", icon: "check" },
      { id: "cancel-one", label: "Cancelar", value: "__CANCEL__", icon: "close" },
    ]);
  }

  function showBulkPreview(parsed: CatalogItemIn[]) {
    setBulkDraft(parsed);
    setStep("confirm_bulk");
    const previewLines = parsed
      .slice(0, 12)
      .map((item, idx) => `${idx + 1}. ${item.name} — ${formatPrice(item.price ?? null)}`);
    if (parsed.length > 12) {
      previewLines.push(`… y ${parsed.length - 12} más`);
    }
    replyAsBot(
      `Detecté ${parsed.length} ${parsed.length === 1 ? "ítem" : "ítems"} en tu lista:\n\n${previewLines.join("\n")}\n\n¿Quieres guardarlos todos en tu catálogo?`,
      [
        { id: "save-bulk", label: "Sí, guardar todos", value: "__SAVE_BULK__", icon: "check" },
        { id: "cancel-bulk", label: "Cancelar", value: "__CANCEL__", icon: "close" },
      ],
    );
  }

  async function saveSingleDraft(toSave: ItemDraft) {
    setSaving(true);
    setTyping(true);
    try {
      const created = await catalogApi.create({
        name: toSave.name.trim(),
        item_type: toSave.item_type,
        price: toSave.price,
        currency: "USD",
        category: toSave.category?.trim() || null,
        description: toSave.description?.trim() || null,
        is_active: true,
      });
      setItems((prev) => [created, ...prev]);
      setDraft(EMPTY_DRAFT);
      setStep("menu");
      setTyping(false);
      toast.success("Producto guardado en tu catálogo");
      setMessages((prev) => [
        ...prev,
        {
          id: `b-saved-${Date.now()}`,
          sender: "bot",
          text: `¡Listo! Guardé "${created.name}" (${formatPrice(created.price, created.currency)}) y tu agente ya lo puede consultar. ¿Qué deseas hacer ahora?`,
          options: [
            { id: "after-one", label: "Agregar otro producto", value: "__ONE_BY_ONE__", icon: "plus" },
            { id: "after-bulk", label: "Pegar lista", value: "__BULK__", icon: "fileText" },
            { id: "after-view", label: "Ver mi catálogo", value: "__VIEW_CATALOG__", icon: "package" },
          ],
          time: formatTime(),
        },
      ]);
    } catch (err) {
      setTyping(false);
      replyAsBot(`No pude guardar el producto: ${errorText(err)}. ¿Intentamos de nuevo?`, [
        { id: "retry-one", label: "Reintentar guardado", value: "__SAVE_ONE__", icon: "refresh" },
        { id: "cancel-retry", label: "Cancelar", value: "__CANCEL__", icon: "close" },
      ]);
    } finally {
      setSaving(false);
    }
  }

  async function saveBulkList(list: CatalogItemIn[]) {
    if (list.length === 0) return;
    setSaving(true);
    setTyping(true);
    try {
      const created = await catalogApi.bulkCreate(list);
      setItems((prev) => [...created, ...prev]);
      setBulkDraft([]);
      setStep("menu");
      setTyping(false);
      toast.success(`${created.length} ítems guardados en tu catálogo`);
      setMessages((prev) => [
        ...prev,
        {
          id: `b-bulk-${Date.now()}`,
          sender: "bot",
          text: `¡Listo! Se guardaron ${created.length} ítems en tu catálogo. Tu agente ya puede responder precios y detalles de todos ellos.`,
          options: [
            { id: "after-one-2", label: "Agregar otro producto", value: "__ONE_BY_ONE__", icon: "plus" },
            { id: "after-bulk-2", label: "Pegar otra lista", value: "__BULK__", icon: "fileText" },
            { id: "after-view-2", label: "Ver mi catálogo", value: "__VIEW_CATALOG__", icon: "package" },
          ],
          time: formatTime(),
        },
      ]);
    } catch (err) {
      setTyping(false);
      replyAsBot(`No pude guardar la lista: ${errorText(err)}. ¿Intentamos de nuevo?`, [
        { id: "retry-bulk", label: "Reintentar guardado", value: "__SAVE_BULK__", icon: "refresh" },
        { id: "cancel-bulk-retry", label: "Cancelar", value: "__CANCEL__", icon: "close" },
      ]);
    } finally {
      setSaving(false);
    }
  }

  async function toggleActive(item: CatalogItem) {
    setBusyItemId(item.id);
    try {
      const updated = await catalogApi.update(item.id, { is_active: !item.is_active });
      setItems((prev) => prev.map((it) => (it.id === updated.id ? updated : it)));
      toast.success(updated.is_active ? "Marcado como disponible" : "Marcado como agotado");
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      setBusyItemId(null);
    }
  }

  async function deleteItem(item: CatalogItem) {
    setBusyItemId(item.id);
    try {
      await catalogApi.remove(item.id);
      setItems((prev) => prev.filter((it) => it.id !== item.id));
      toast.success("Producto eliminado del catálogo");
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      setBusyItemId(null);
    }
  }

  function handleUserAction(rawValue: string, displayLabel?: string) {
    if (typing || saving) return;

    if (rawValue === "__VIEW_CATALOG__") {
      setCatalogOpen(true);
      return;
    }

    const shown = (displayLabel || rawValue).trim();
    if (!shown) return;

    setMessages((prev) => [
      ...prev.map((m) => (m.options ? { ...m, options: undefined } : m)),
      { id: `u-${Date.now()}`, sender: "user", text: shown, time: formatTime() },
    ]);

    if (rawValue === "__CANCEL__") {
      setDraft(EMPTY_DRAFT);
      setBulkDraft([]);
      setStep("menu");
      replyAsBot("Cancelado. ¿Cómo quieres continuar con tu catálogo?", menuOptions());
      return;
    }

    if (rawValue === "__ONE_BY_ONE__") {
      setDraft(EMPTY_DRAFT);
      setStep("name");
      replyAsBot("Perfecto. ¿Cuál es el nombre del producto o servicio?");
      return;
    }

    if (rawValue === "__BULK__") {
      setBulkDraft([]);
      setStep("bulk_input");
      replyAsBot(
        "Pega tu lista aquí (un producto por línea). Por ejemplo:\nEmpanada de carne - $2.50\nMalta - $1.50\nCombo familiar - $15",
        [{ id: "cancel-bulk-in", label: "Cancelar", value: "__CANCEL__", icon: "close" }],
      );
      return;
    }

    if (rawValue === "__SAVE_ONE__" && step === "confirm_one") {
      void saveSingleDraft(draft);
      return;
    }

    if (rawValue === "__SAVE_BULK__" && step === "confirm_bulk") {
      void saveBulkList(bulkDraft);
      return;
    }

    if (step === "menu") {
      if (shown.includes("\n")) {
        const parsed = parseBulkCatalogLines(shown);
        if (parsed.length > 0) {
          showBulkPreview(parsed);
          return;
        }
      }
      const singleParsed = parseBulkCatalogLines(shown);
      if (singleParsed.length === 1 && singleParsed[0].price !== null) {
        const p = singleParsed[0];
        const next: ItemDraft = {
          name: p.name,
          item_type: "product",
          price: p.price ?? null,
          category: null,
          description: null,
        };
        setDraft(next);
        showOnePreview(next);
        return;
      }
      const next: ItemDraft = { ...EMPTY_DRAFT, name: shown.slice(0, 160) };
      setDraft(next);
      setStep("type");
      replyAsBot(`¿"${next.name}" es un producto o un servicio?`, [
        { id: "type-prod", label: "Producto", value: "product", icon: "package" },
        { id: "type-serv", label: "Servicio", value: "service", icon: "briefcase" },
      ]);
      return;
    }

    if (step === "name") {
      if (shown.length < 2) {
        replyAsBot("Escribe un nombre de al menos 2 letras para el producto o servicio.");
        return;
      }
      const next: ItemDraft = { ...EMPTY_DRAFT, name: shown.slice(0, 160) };
      setDraft(next);
      setStep("type");
      replyAsBot(`¿"${next.name}" es un producto o un servicio?`, [
        { id: "type-prod", label: "Producto", value: "product", icon: "package" },
        { id: "type-serv", label: "Servicio", value: "service", icon: "briefcase" },
      ]);
      return;
    }

    if (step === "type") {
      const lower = rawValue.toLowerCase();
      const itemType: CatalogItemType = lower.includes("serv") ? "service" : "product";
      const next: ItemDraft = { ...draft, item_type: itemType };
      setDraft(next);
      setStep("price");
      replyAsBot(`¿Cuál es el precio en USD de "${next.name}"? (Ej: 12.50)`, [
        { id: "no-price", label: "Sin precio / Consultar", value: "__NO_PRICE__" },
      ]);
      return;
    }

    if (step === "price") {
      const parsed = parseSinglePrice(rawValue);
      if (!parsed.ok) {
        replyAsBot("Indica un monto válido en USD (por ejemplo 12.50) o elige «Sin precio / Consultar».", [
          { id: "no-price-retry", label: "Sin precio / Consultar", value: "__NO_PRICE__" },
        ]);
        return;
      }
      const next: ItemDraft = { ...draft, price: parsed.price };
      setDraft(next);
      setStep("category");
      replyAsBot("¿En qué categoría va? (Opcional, por ejemplo: Bebidas, Combos, Cortes)", [
        { id: "skip-cat", label: "Omitir", value: "__SKIP__" },
      ]);
      return;
    }

    if (step === "category") {
      const category = rawValue === "__SKIP__" || /^omitir$/i.test(shown) ? null : shown.slice(0, 80);
      const next: ItemDraft = { ...draft, category };
      setDraft(next);
      setStep("description");
      replyAsBot("Agrega una descripción corta (opcional, ej: ingredientes, talla o duración):", [
        { id: "skip-desc", label: "Omitir", value: "__SKIP__" },
      ]);
      return;
    }

    if (step === "description") {
      const description = rawValue === "__SKIP__" || /^omitir$/i.test(shown) ? null : shown.slice(0, 500);
      const next: ItemDraft = { ...draft, description };
      setDraft(next);
      showOnePreview(next);
      return;
    }

    if (step === "bulk_input") {
      const parsed = parseBulkCatalogLines(shown);
      if (parsed.length === 0) {
        replyAsBot(
          "No encontré líneas válidas. Escribe o pega al menos un producto por línea (ej: Empanada de carne - $2.50).",
          [{ id: "cancel-bulk-empty", label: "Cancelar", value: "__CANCEL__", icon: "close" }],
        );
        return;
      }
      showBulkPreview(parsed);
      return;
    }

    if (step === "confirm_one") {
      if (/^(s[ií]|si|ok|guardar|confirmar)/i.test(shown)) {
        void saveSingleDraft(draft);
      } else {
        replyAsBot("¿Guardamos este producto o prefieres cancelar?", [
          { id: "save-one-2", label: "Sí, guardar producto", value: "__SAVE_ONE__", icon: "check" },
          { id: "cancel-one-2", label: "Cancelar", value: "__CANCEL__", icon: "close" },
        ]);
      }
      return;
    }

    if (step === "confirm_bulk") {
      if (/^(s[ií]|si|ok|guardar|confirmar)/i.test(shown)) {
        void saveBulkList(bulkDraft);
      } else {
        replyAsBot("¿Guardamos todos los ítems detectados o cancelamos?", [
          { id: "save-bulk-2", label: "Sí, guardar todos", value: "__SAVE_BULK__", icon: "check" },
          { id: "cancel-bulk-2", label: "Cancelar", value: "__CANCEL__", icon: "close" },
        ]);
      }
    }
  }

  function handleSubmit(event?: FormEvent) {
    event?.preventDefault();
    const text = input.trim();
    if (!text) return;
    setInput("");
    handleUserAction(text);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      handleSubmit();
    }
  }

  if (loading) {
    return (
      <main className="page">
        <div className="center-box">
          <Spinner label="Cargando tu catálogo" size={28} />
        </div>
      </main>
    );
  }

  if (loadError) {
    return (
      <main className="page">
        <p className="muted">{loadError}</p>
      </main>
    );
  }

  const hasStarted = messages.some((m) => m.sender === "user");

  return (
    <div
      className={
        hasStarted ? "Saint-page Saint-embedded Saint-started" : "Saint-page Saint-embedded Saint-idle"
      }
    >
      <main className="Saint-card" aria-label="Constructor conversacional de catálogo">
        <div className="Saint-head">
          <div className="Saint-head-profile">
            <SaintAvatar size="lg" />
            <div>
              <h1 className="Saint-head-title">Constructor de catálogo</h1>
              <span className="Saint-head-status">
                <span className="Saint-head-dot" />
                {typing || saving
                  ? "Guardando…"
                  : `Catálogo activo · ${items.length} ${items.length === 1 ? "producto" : "productos"}`}
              </span>
            </div>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <Link to={profileLink("/agente/catalogo", profileId)} className="Saint-head-pill" style={{ textDecoration: "none" }}>
              <Icon name="arrowLeft" size={14} /> Catálogo
            </Link>
            <Button variant="secondary" small onClick={() => setCatalogOpen(true)}>
              Ver catálogo ({items.length})
            </Button>
          </div>
        </div>

        {!hasStarted && (
          <section className="Saint-welcome" aria-label="Crear catálogo con chat">
            <SaintAvatar size="lg" />
            <h1 className="Saint-welcome-title">Arma tu catálogo conversando</h1>
            <p className="Saint-welcome-sub">
              {items.length > 0
                ? `Ya tienes ${items.length} ${items.length === 1 ? "producto guardado" : "productos guardados"}. Agrega nuevos productos uno a uno o pega tu lista completa.`
                : "Agrega tus productos o servicios uno a uno, o pega una lista completa con precios para que tu agente responda al instante."}
            </p>
            <div className="Saint-options" style={{ justifyContent: "center", marginTop: 6 }}>
              {menuOptions().map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  className="Saint-option-btn"
                  onClick={() => handleUserAction(opt.value, opt.label)}
                >
                  {opt.icon && <Icon name={opt.icon} size={16} />}
                  <span>{opt.label}</span>
                </button>
              ))}
            </div>
          </section>
        )}

        <div className="Saint-stream" role="log" aria-live="polite">
          <div className="Saint-stream-inner">
            <span className="Saint-day-pill">Hoy</span>

            {messages.map((m) => (
              <div key={m.id} className={m.sender === "user" ? "Saint-row Saint-row-user" : "Saint-row Saint-row-bot"}>
                {m.sender === "bot" ? (
                  <>
                    <SaintAvatar size="sm" />
                    <div className="Saint-msg-col">
                      <div className="Saint-bubble Saint-bubble-bot">
                        <div>{m.text}</div>
                        <span className="Saint-time">{m.time}</span>
                      </div>

                      {m.options && m.options.length > 0 && (
                        <div className="Saint-options" role="group" aria-label="Opciones rápidas">
                          {m.options.map((opt) => (
                            <button
                              key={opt.id}
                              type="button"
                              className="Saint-option-btn"
                              disabled={typing || saving}
                              onClick={() => handleUserAction(opt.value, opt.label)}
                            >
                              {opt.icon && <Icon name={opt.icon} size={16} />}
                              <span>{opt.label}</span>
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  </>
                ) : (
                  <div className="Saint-bubble Saint-bubble-user">
                    <span>{m.text}</span>
                    <span className="Saint-time">
                      {m.time}
                      <span aria-hidden="true">✓✓</span>
                    </span>
                  </div>
                )}
              </div>
            ))}

            {typing && (
              <div className="Saint-row Saint-row-bot" aria-label="Saint está procesando">
                <SaintAvatar size="sm" />
                <div className="Saint-bubble Saint-bubble-bot Saint-typing">
                  <span />
                  <span />
                  <span />
                </div>
              </div>
            )}
            <div ref={endRef} />
          </div>
        </div>

        <div className="Saint-composer-shell">
          <form className="Saint-composer" onSubmit={handleSubmit}>
            <div className="Saint-input-wrap">
              <textarea
                ref={inputRef}
                rows={1}
                className="Saint-input"
                style={{ resize: "none", fontFamily: "inherit", lineHeight: 1.4 }}
                placeholder={
                  step === "bulk_input"
                    ? "Pega tu lista (una línea por producto)..."
                    : "Escribe un producto (ej: Pizza margarita $12) o pega tu lista..."
                }
                value={input}
                disabled={typing || saving}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={handleKeyDown}
                aria-label="Escribe o pega productos para tu catálogo"
              />
            </div>
            <button
              type="submit"
              className="Saint-send"
              disabled={typing || saving || !input.trim()}
              aria-label="Enviar"
            >
              {saving ? <Icon name="spinner" size={18} className="spin" /> : <Icon name="send" size={18} />}
            </button>
          </form>
        </div>
      </main>

      {catalogOpen && (
        <Modal wide title={`Tu catálogo (${items.length})`} onClose={() => setCatalogOpen(false)}>
          {items.length === 0 ? (
            <p className="muted" style={{ margin: 0 }}>
              Todavía no tienes productos en tu catálogo. Agrégalos uno a uno o pega una lista desde el chat.
            </p>
          ) : (
            <div className="stack" style={{ gap: 10 }}>
              {items.map((item) => {
                const isBusy = busyItemId === item.id;
                return (
                  <div
                    key={item.id}
                    className="card"
                    style={{
                      padding: "12px 14px",
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      gap: 12,
                      flexWrap: "wrap",
                    }}
                  >
                    <div style={{ minWidth: 0, flex: "1 1 220px" }}>
                      <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                        <strong>{item.name}</strong>
                        <span className={item.is_active ? "pill pill-success" : "pill pill-muted"}>
                          {item.is_active ? "Disponible" : "Agotado"}
                        </span>
                        {item.category && <span className="pill pill-ice">{item.category}</span>}
                      </div>
                      <div className="muted" style={{ fontSize: "0.86rem", marginTop: 4 }}>
                        {item.item_type === "service" ? "Servicio" : "Producto"} ·{" "}
                        {formatPrice(item.price, item.currency)}
                        {item.description ? ` · ${item.description}` : ""}
                      </div>
                    </div>
                    <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                      <Button
                        variant="secondary"
                        small
                        disabled={isBusy}
                        onClick={() => void toggleActive(item)}
                      >
                        {item.is_active ? "Marcar agotado" : "Marcar disponible"}
                      </Button>
                      <Button
                        variant="danger"
                        small
                        icon="trash"
                        disabled={isBusy}
                        onClick={() => void deleteItem(item)}
                        aria-label={`Eliminar ${item.name}`}
                      >
                        Eliminar
                      </Button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </Modal>
      )}
    </div>
  );
}
