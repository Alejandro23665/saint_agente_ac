/**
 * Historial de conversaciones: /historial. Todas las conversaciones (abiertas y cerradas,
 * de WhatsApp e Instagram) para encontrar una a través de los días: por texto (nombre,
 * teléfono y lo que se escribió), canal, estado y rango de fechas. Las filas se separan
 * por día. Al elegir una se abre a la derecha, igual que en la bandeja.
 */
import { useEffect, useState } from "react";
import { useLocation, useParams, useSearchParams } from "react-router-dom";

import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { ConversationPane } from "../components/ConversationPane";
import { ConversationRow } from "../components/ConversationRow";
import { ConversationTabs, ConversationTools } from "../components/ConversationTabs";
import { EmptyState, Spinner } from "../components/Feedback";
import { SelectField, TextField } from "../components/Field";
import { Icon } from "../components/Icon";
import { dayLabel, hasHistoryFilters, historyFiltersFromParams } from "../lib/inbox";
import { useInboxList } from "../lib/useInboxList";

export function History() {
  const { id } = useParams();
  const location = useLocation();
  const [params, setParams] = useSearchParams();
  const filters = historyFiltersFromParams(params);
  const list = useInboxList(filters);
  const [search, setSearch] = useState(filters.q ?? "");

  function setParam(name: string, value: string | null) {
    const next = new URLSearchParams(params);
    if (value) next.set(name, value);
    else next.delete(name);
    setParams(next, { replace: true });
  }

  // La búsqueda espera a que termines de escribir.
  useEffect(() => {
    const wanted = search.trim();
    if (wanted === (params.get("q")?.trim() ?? "")) return;
    const timer = window.setTimeout(() => setParam("q", wanted || null), 350);
    return () => window.clearTimeout(timer);
  }, [search, params]);

  const queryParam = params.get("q") ?? "";
  useEffect(() => {
    setSearch((current) => (current.trim() === queryParam.trim() ? current : queryParam));
  }, [queryParam]);

  const filterCount = [
    filters.q, filters.date_from, filters.date_to, filters.channel,
    filters.status !== "all", params.get("msg") === "0",
  ].filter(Boolean).length;
  const active = hasHistoryFilters(filters);
  const listLink = "/historial" + location.search;
  const rangeProblem =
    filters.date_from && filters.date_to && filters.date_from > filters.date_to ? "La fecha «Desde» debe ser anterior a «Hasta»." : null;

  function clear() {
    setParams(new URLSearchParams(), { replace: true });
    setSearch("");
  }

  // Separador por día: se pone una vez al cambiar de día.
  let lastDay = "";

  return (
    <main className="inbox inbox-live" data-detail={id ? "true" : "false"}>
      <aside className="inbox-list" aria-label="Historial de conversaciones">
        <div className="inbox-filters">
          <h1>Conversaciones</h1>
          <ConversationTools count={filterCount} clear={clear}>
            <div className="search">
              <Icon name="search" size={16} />
              <input
                type="search"
                data-autofocus
                className="input"
                placeholder="Buscar por nombre, teléfono o mensaje"
                aria-label="Buscar en el historial"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
            {search.trim() && (
              <label className="check" htmlFor="en-mensajes">
                <input
                  id="en-mensajes"
                  type="checkbox"
                  checked={params.get("msg") !== "0"}
                  onChange={(e) => setParam("msg", e.target.checked ? null : "0")}
                />
                Buscar también dentro de los mensajes
              </label>
            )}
            <div className="filter-row">
              <TextField
                label="Desde"
                type="date"
                value={params.get("from") ?? ""}
                max={params.get("to") || undefined}
                onChange={(e) => setParam("from", e.target.value || null)}
              />
              <TextField
                label="Hasta"
                type="date"
                value={params.get("to") ?? ""}
                min={params.get("from") || undefined}
                onChange={(e) => setParam("to", e.target.value || null)}
              />
            </div>
            {rangeProblem && (
              <span className="field-error" role="alert">
                {rangeProblem}
              </span>
            )}
            <div className="filter-row">
              <SelectField label="Canal" value={filters.channel ?? ""} onChange={(e) => setParam("channel", e.target.value || null)}>
                <option value="">WhatsApp e Instagram</option>
                <option value="whatsapp">WhatsApp</option>
                <option value="instagram">Instagram</option>
              </SelectField>
              <SelectField
                label="Estado"
                value={filters.status === "all" ? "" : (filters.status ?? "")}
                onChange={(e) => setParam("status", e.target.value || null)}
              >
                <option value="">Abiertas y cerradas</option>
                <option value="open">Solo abiertas</option>
                <option value="closed">Solo cerradas</option>
              </SelectField>
            </div>
          </ConversationTools>
          <ConversationTabs />
        </div>

        {list.error && (
          <Alert kind="error" title="No pudimos cargar el historial">
            {list.error}{" "}
            <button type="button" className="link-button" onClick={() => void list.reload()}>
              Reintentar
            </button>
          </Alert>
        )}

        <div className="conv-list" role="list" aria-label="Lista del historial">
          {list.loading ? (
            <div className="center-box">
              <Spinner label="Cargando el historial" size={28} />
            </div>
          ) : list.rows.length === 0 && !list.error ? (
            <EmptyState icon="chat" title={active ? "Ninguna conversación coincide" : "Todavía no hay conversaciones"}>
              {active ? "Prueba con otro texto o amplía las fechas." : "Aquí quedarán todas las conversaciones de WhatsApp e Instagram."}
            </EmptyState>
          ) : (
            list.rows.map((c) => {
              const day = dayLabel(c.last_message_at ?? c.created_at);
              const heading = day !== lastDay;
              lastDay = day;
              return (
                <div key={c.id} role="listitem">
                  {heading && <p className="conv-day">{day}</p>}
                  <ConversationRow conversation={c} selected={c.id === id} search={location.search} base="/historial" />
                </div>
              );
            })
          )}
          {list.hasMore && !list.loading && (
            <div className="conv-more">
              <Button variant="secondary" small onClick={() => void list.loadMore()} busy={list.loadingMore}>
                Ver más antiguas
              </Button>
            </div>
          )}
        </div>
      </aside>

      <div className="inbox-pane">
        {id ? (
          <ConversationPane key={id} id={id} backTo={listLink} />
        ) : (
          <EmptyState icon="chat" title="Elige una conversación">
            Toca una del historial para leerla completa.
          </EmptyState>
        )}
      </div>
    </main>
  );
}
