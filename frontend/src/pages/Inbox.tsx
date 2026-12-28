import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useLocation, useParams, useSearchParams } from "react-router-dom";

import { inboxApi } from "../api/inbox";
import { readKey, useSpace } from "../simple/Workspace";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { ConversationPane } from "../components/ConversationPane";
import { ConversationRow } from "../components/ConversationRow";
import { ConversationTabs, ConversationTools } from "../components/ConversationTabs";
import { EmptyState, Spinner } from "../components/Feedback";
import { SelectField } from "../components/Field";
import { Icon } from "../components/Icon";
import { useDashboard } from "../layout/dashboard";
import { phone as formatPhone } from "../lib/format";
import { filtersFromParams, hasActiveFilters } from "../lib/inbox";
import { useInboxList } from "../lib/useInboxList";

function ChannelLink({ to, name, accounts }: { to: string; name: string; accounts: { status: string }[] | null }) {
  const connected = accounts?.filter((account) => account.status === "open").length;
  const label = !accounts
    ? "Ver estado"
    : !accounts.length
      ? "Sin configurar"
      : connected
        ? `${connected} de ${accounts.length} en línea`
        : "Sin conexión activa";
  return (
    <Link className="inbox-channel" to={to}>
      <strong>{name}</strong>
      <span>{label}</span>
      <Icon name="chevronRight" size={16} />
    </Link>
  );
}

export function Inbox() {
  const { id } = useParams();
  const location = useLocation();
  const [params, setParams] = useSearchParams();
  const { numbers, instagram } = useDashboard();
  const filters = filtersFromParams(params);
  const list = useInboxList(filters);
  const [search, setSearch] = useState(filters.q ?? "");

  const filterCount = [
    filters.q,
    filters.status === "closed",
    filters.mode,
    filters.channel,
    filters.number_id,
    filters.waiting,
    filters.mine,
    params.get("msg") === "1",
  ].filter(Boolean).length;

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
    const timer = window.setTimeout(() => setParam("q", wanted || null), 300);
    return () => window.clearTimeout(timer);
  }, [search, params]);

  // Si la búsqueda cambia desde fuera (atrás del navegador, "Quitar filtros"), el cuadro se
  // pone al día. Cambiar otro filtro no toca lo que estás escribiendo.
  const queryParam = params.get("q") ?? "";
  useEffect(() => {
    setSearch((current) => (current.trim() === queryParam.trim() ? current : queryParam));
  }, [queryParam]);

  const active = hasActiveFilters(filters);
  const { scope } = useSpace();
  const navigate = useNavigate();
  const entering = useRef(!id && !location.search && !location.state?.showList);
  useEffect(() => {
    if (id || location.search || location.state?.showList) entering.current = false;
    if (!entering.current || list.loading || list.error || !list.rows.length) return;
    const last = readKey(scope + "last");
    if (window.innerWidth <= 860 && !last) return;
    let live = true;
    async function resume() {
      let next = list.rows.find((row) => row.id === last);
      if (!next && last && list.hasMore && /^[a-z0-9-]+$/i.test(last)) {
        const saved = await inboxApi.get(last).catch(() => null);
        if (saved?.status === "open") next = saved;
      }
      next ??= list.rows.find((row) => row.waiting_reply);
      if (!next && list.hasMore) {
        next = (await inboxApi.list({ waiting: true, limit: 1 }).catch(() => []))[0];
      }
      if (!live || !entering.current) return;
      entering.current = false;
      navigate("/bandeja/" + (next ?? list.rows[0]).id, { replace: true });
    }
    void resume();
    return () => {
      live = false;
    };
  }, [id, location.search, location.state, list.rows, list.loading, list.error, list.hasMore, navigate, scope]);
  const vacant = !id && !list.rows.length;
  const several = (numbers?.length ?? 0) > 1;
  const listLink = { pathname: "/bandeja", search: location.search };

  function clear() {
    setParams(new URLSearchParams(), { replace: true });
    setSearch("");
  }

  return (
    <main className="inbox inbox-live" data-vacant={vacant || undefined} data-detail={id ? "true" : "false"}>
      <aside className="inbox-list" aria-label="Conversaciones">
        <div className="inbox-filters">
          <h1>Conversaciones</h1>
          <ConversationTools count={filterCount} clear={clear}>
            <div className="search">
              <Icon name="search" size={16} />
              <input
                type="search"
                data-autofocus
                className="input"
                placeholder="Nombre o teléfono"
                aria-label="Buscar por nombre o teléfono"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
            <div className="segmented" role="group" aria-label="Estado de la conversación">
              <button
                type="button"
                aria-pressed={filters.status === "open"}
                onClick={() => setParam("status", null)}
              >
                Abiertas
              </button>
              <button
                type="button"
                aria-pressed={filters.status === "closed"}
                onClick={() => setParam("status", "closed")}
              >
                Cerradas
              </button>
            </div>
            <div className="filter-row">
              <SelectField
                label="Quién atiende"
                value={filters.mode ?? ""}
                onChange={(e) => setParam("mode", e.target.value || null)}
              >
                <option value="">Todas</option>
                <option value="bot">Agente IA</option>
                <option value="human">Una persona</option>
              </SelectField>
              <SelectField
                label="Canal"
                value={filters.channel ?? ""}
                onChange={(e) => setParam("channel", e.target.value || null)}
              >
                <option value="">WhatsApp e Instagram</option>
                <option value="whatsapp">WhatsApp</option>
                <option value="instagram">Instagram</option>
              </SelectField>
              {several && (
                <SelectField
                  label="Número"
                  value={filters.number_id ?? ""}
                  onChange={(e) => setParam("number", e.target.value || null)}
                >
                  <option value="">Todos</option>
                  {numbers?.map((n) => (
                    <option key={n.id} value={n.id}>
                      {n.phone ? formatPhone(n.phone) : "Sin vincular"}
                    </option>
                  ))}
                </SelectField>
              )}
            </div>
            <div className="row" style={{ flexWrap: "wrap", gap: "8px 16px" }}>
              <label className="check">
                <input
                  type="checkbox"
                  checked={!!filters.waiting}
                  onChange={(e) => setParam("waiting", e.target.checked ? "1" : null)}
                />
                Esperan respuesta
              </label>
              <label className="check" htmlFor="solo-mias">
                <input
                  id="solo-mias"
                  type="checkbox"
                  checked={Boolean(filters.mine)}
                  onChange={(e) => setParam("mine", e.target.checked ? "1" : null)}
                />
                Solo las asignadas a mí
              </label>
              <label className="check" htmlFor="buscar-mensajes">
                <input
                  id="buscar-mensajes"
                  type="checkbox"
                  checked={params.get("msg") === "1"}
                  onChange={(e) => setParam("msg", e.target.checked ? "1" : null)}
                />
                Buscar también en mensajes
              </label>
            </div>
          </ConversationTools>
          <ConversationTabs />
        </div>

        {list.error && (
          <Alert kind="error" title="No pudimos cargar la bandeja">
            {list.error}{" "}
            <button type="button" className="link-button" onClick={() => void list.reload()}>
              Reintentar
            </button>
          </Alert>
        )}

        <div className="conv-list" role="list" aria-label="Lista de conversaciones">
          {list.loading ? (
            <div className="center-box">
              <Spinner label="Cargando las conversaciones" size={28} />
            </div>
          ) : list.rows.length === 0 && !list.error ? (
            active ? (
              <EmptyState
                icon="chat"
                title="Ninguna conversación coincide"
                action={
                  <Button variant="secondary" small onClick={clear}>
                    Quitar filtros
                  </Button>
                }
              >
                Prueba con otro nombre o cambia los filtros.
              </EmptyState>
            ) : (
              <section className="inbox-welcome" role="listitem">
                <h2>Todavía no hay conversaciones</h2>
                <p>
                  Los mensajes nuevos de WhatsApp e Instagram aparecerán aquí. Puedes consultar las conversaciones
                  anteriores en el <Link to="/historial">historial</Link>.
                </p>
                <h3>Canales del negocio</h3>
                <ChannelLink name="WhatsApp" to="/cuenta/telefono" accounts={numbers} />
                <ChannelLink name="Instagram" to="/cuenta/instagram" accounts={instagram} />
              </section>
            )
          ) : (
            list.rows.map((c) => (
              <div key={c.id} role="listitem">
                <ConversationRow
                  conversation={c}
                  selected={c.id === id}
                  search={location.search}
                  base="/bandeja"
                />
              </div>
            ))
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
          <ConversationPane key={id} id={id} backTo={listLink.pathname + listLink.search} />
        ) : vacant ? null : (
          <EmptyState icon="chat" title="Elige una conversación">
            Toca una de la lista para ver quién es y cómo la atiende tu agente.
          </EmptyState>
        )}
      </div>
    </main>
  );
}
