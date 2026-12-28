/** Piezas puras de la bandeja: filtros en la dirección, mezcla de páginas y textos. */
import type { Channel, Conversation, ConversationFilters, ConversationMode } from "../api/types";
import { phone } from "./format";

export const INBOX_PAGE_SIZE = 30; // el mismo que usa la API por defecto

/** Los filtros tal como viajan en la dirección: ?status=closed&mode=human&mine=1&number=...&q=ana&msg=1 */
export function filtersFromParams(params: URLSearchParams): ConversationFilters {
  const mode = params.get("mode");
  const q = params.get("q")?.trim() || undefined;
  return {
    status: params.get("status") === "closed" ? "closed" : "open",
    mode: mode === "bot" || mode === "human" ? (mode as ConversationMode) : undefined,
    waiting: params.get("waiting") === "1" || undefined,
    mine: params.get("mine") === "1" || undefined,
    number_id: params.get("number") || undefined,
    channel: channelFrom(params.get("channel")),
    q,
    in_messages: q && params.get("msg") === "1" ? true : undefined,
  };
}

export function channelFrom(value: string | null): Channel | undefined {
  return value === "whatsapp" || value === "instagram" ? value : undefined;
}

export const CHANNEL_LABEL: Record<Channel, string> = { whatsapp: "WhatsApp", instagram: "Instagram" };

const DAY = /^\d{4}-\d{2}-\d{2}$/;

/**
 * Los filtros del historial en la dirección: ?q=ana&msg=0&channel=instagram&status=closed
 * &from=2026-11-01&to=2026-11-15. Sin estado: todas (abiertas y cerradas). Buscar dentro de
 * los mensajes va encendido salvo msg=0.
 */
export function historyFiltersFromParams(params: URLSearchParams): ConversationFilters {
  const status = params.get("status");
  const from = params.get("from");
  const to = params.get("to");
  const q = params.get("q")?.trim() || undefined;
  return {
    status: status === "open" || status === "closed" ? status : "all",
    channel: channelFrom(params.get("channel")),
    q,
    in_messages: q && params.get("msg") !== "0" ? true : undefined,
    date_from: from && DAY.test(from) ? from : undefined,
    date_to: to && DAY.test(to) ? to : undefined,
  };
}

export function hasHistoryFilters(filters: ConversationFilters): boolean {
  return Boolean(filters.q || filters.channel || filters.date_from || filters.date_to || filters.status !== "all");
}

/** El día de un mensaje para separar el historial: Hoy, Ayer o "lunes 10 de noviembre". */
export function dayLabel(value: string | null, now: Date = new Date()): string {
  if (!value) return "Sin mensajes";
  const date = new Date(value);
  const start = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const diff = Math.round((start(now) - start(date)) / 86_400_000);
  if (diff === 0) return "Hoy";
  if (diff === 1) return "Ayer";
  const text = date.toLocaleDateString("es", {
    weekday: "long",
    day: "numeric",
    month: "long",
    ...(date.getFullYear() !== now.getFullYear() ? { year: "numeric" } : {}),
  });
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** ¿Hay algún filtro puesto aparte de "abiertas"? */
export function hasActiveFilters(filters: ConversationFilters): boolean {
  return Boolean(
    filters.status === "closed" || filters.mode || filters.waiting || filters.mine || filters.number_id || filters.channel || filters.q,
  );
}

function time(c: Conversation): number {
  return c.last_message_at ? Date.parse(c.last_message_at) : Number.NEGATIVE_INFINITY;
}

/**
 * Junta la primera página recién pedida con lo que ya estaba cargado, para que un aviso
 * en tiempo real no borre las páginas más antiguas que la persona ya abrió.
 * - Las filas de la página nueva mandan (cambió su estado, su último mensaje...).
 * - Se conservan las filas más antiguas que la última de la página nueva.
 * - Las demás ya no cumplen el filtro (se cerraron, las tomó alguien...) y se quitan.
 */
export function mergeFirstPage(previous: Conversation[], fresh: Conversation[], pageSize = INBOX_PAGE_SIZE): Conversation[] {
  if (fresh.length < pageSize) return fresh;
  const oldest = time(fresh[fresh.length - 1]);
  const ids = new Set(fresh.map((c) => c.id));
  return [...fresh, ...previous.filter((c) => !ids.has(c.id) && time(c) < oldest)];
}

export function contactName(c: Pick<Conversation, "contact">): string {
  return c.contact.name?.trim() || (c.contact.phone ? phone(c.contact.phone) : "Contacto sin nombre");
}

/** Lo que se ve debajo del nombre: el último mensaje, o por qué no hay texto. */
export function previewText(c: Pick<Conversation, "last_message">): string {
  if (!c.last_message) return "Sin mensajes todavía";
  const text = c.last_message.text?.trim();
  const body = text ? text.replace(/\s+/g, " ") : "Mensaje sin texto (audio, foto u otro archivo)";
  return c.last_message.direction === "outbound" ? `Tú: ${body}` : body;
}
