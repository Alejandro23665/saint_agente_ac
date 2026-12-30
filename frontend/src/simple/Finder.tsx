import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { api } from "../api/client";
import { crmApi, type CustomerCard } from "../api/crm";
import { inboxApi } from "../api/inbox";
import type { Conversation } from "../api/types";
import { useAuth, useRole } from "../auth/session";
import { Modal } from "../components/Modal";
import { Button } from "../components/Button";
import { useDashboard, useInboxCounts } from "../layout/dashboard";
import { contactName, previewText } from "../lib/inbox";
import { errorText } from "../lib/useResource";

import { destinations } from "./destinations";
const normalize = (s: string) =>
  s
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "");
export function Finder({ initial, close }: { initial: string; close: () => void }) {
  const { pathname } = useLocation();
  const { session } = useAuth();
  const { canEdit } = useRole();
  const { hours, agent, numbers, instagram, tenant } = useDashboard();
  const counts = useInboxCounts();
  const [text, setText] = useState(initial);
  const [intent, setIntent] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [customers, setCustomers] = useState<CustomerCard[]>([]);
  const [chats, setChats] = useState<Conversation[]>([]);
  const [context, setContext] = useState<Conversation>();
  const [partial, setPartial] = useState(false);
  const id = pathname.match(/^\/(?:bandeja|historial)\/([^/]+)$/)?.[1];
  const customerId = pathname.match(/^\/clientes\/([^/]+)$/)?.[1];
  const [profile, setProfile] = useState<CustomerCard>();
  useEffect(() => {
    if (customerId)
      crmApi
        .get(customerId)
        .then(setProfile)
        .catch(() => setProfile(undefined));
  }, [customerId]);
  const q = text.trim();
  useEffect(() => {
    if (id)
      inboxApi
        .get(id)
        .then(setContext)
        .catch(() => setContext(undefined));
  }, [id]);
  useEffect(() => {
    setCustomers([]);
    setChats([]);
    setPartial(false);
    if (q.length < 2 || q.length > 100) return;
    let live = true;
    const timer = setTimeout(async () => {
      const [people, threads] = await Promise.allSettled([
        crmApi.list({ q }),
        inboxApi.list({ q, status: "all", in_messages: true, limit: 5 }),
      ]);
      if (!live) return;
      if (people.status === "fulfilled") setCustomers(people.value.items?.slice(0, 5) ?? []);
      if (threads.status === "fulfilled") setChats(threads.value);
      setPartial(people.status === "rejected" || threads.status === "rejected");
    }, 300);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [q]);
  const words = normalize(q)
    .split(/\W+/)
    .filter((w) => w.length > 2);
  const routes = destinations.filter(
    ([key]) => (key !== "consumo" || canEdit) && (key !== "admin" || session?.user.is_platform_admin),
  );
  const matches = routes.filter(
    ([key, label, , tags]) =>
      !q || key === intent || words.some((w) => normalize(key + " " + label + " " + tags).includes(w)),
  );
  const actions = [
    ["ficha", "Abrir ficha", !context?.contact?.is_group],
    ["oportunidad", "Crear oportunidad", !context?.contact?.is_group],
    ["resumen", "Ver análisis IA", true],
    [
      "borrador",
      "Preparar respuesta con IA",
      context?.status === "open" && !context.opted_out_at && tenant?.subscription?.bot_allowed !== false,
    ],
    ["asignar", "Asignar conversación", canEdit && context?.status === "open"],
    ["cerrar", "Cerrar conversación", context?.status === "open"],
    [
      "tomar",
      "Tomar conversación",
      context?.status === "open" && !(context.mode === "human" && context.assigned?.user_id === session?.user.id),
    ],
    ["devolver", "Devolver al agente", context?.status === "open" && context.mode !== "bot"],
  ] as const;
  const hint = intent || normalize(q);
  const suggested = routes.find(([key]) => key === intent);
  const command = actions.find(([key, , allowed]) => allowed && key === intent);
  async function ask() {
    if (!q || busy) return;
    setBusy(true);
    setError("");
    try {
      const result = await api<{ intent: string }>("/agent/navigate", { method: "POST", body: { question: q } });
      setIntent(result.intent);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  function run(key: string) {
    close();
    window.dispatchEvent(new CustomEvent("saint:action", { detail: { id, key } }));
  }
  return (
    <Modal title="Buscar o preguntarle a Saint" onClose={close} wide>
      <div
        className="finder"
        onKeyDown={(e) => {
          if (!["ArrowDown", "ArrowUp"].includes(e.key)) return;
          const items = Array.from(e.currentTarget.querySelectorAll<HTMLElement>("input,a,button:not(:disabled)"));
          const i = items.indexOf(document.activeElement as HTMLElement);
          e.preventDefault();
          items[(i + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length]?.focus();
        }}
      >
        <div className="row">
          <input
            className="input"
            data-autofocus
            aria-label="Buscar en Saint"
            placeholder="Pantalla, cliente o mensaje…"
            value={text}
            maxLength={300}
            readOnly={busy}
            onChange={(e) => {
              setText(e.target.value);
              setIntent("");
              setError("");
            }}
            onKeyDown={(e) => {
              if (e.key !== "Enter" || e.nativeEvent.isComposing || !q || busy) return;
              if (context && command) return run(command[0]);
              if (context && /este cliente|esta ficha/.test(hint) && !context.contact.is_group)
                return run("ficha");
              const result = e.currentTarget.closest(".finder")?.querySelector<HTMLElement>("a");
              if (result) result.click();
            }}
          />
          <Button small disabled={!q} busy={busy} onClick={ask}>
            Consultar IA
          </Button>
        </div>
        <small className="muted">
          Usa ↑ ↓ y Enter para abrir. «Consultar IA» envía tu pregunta al modelo para sugerir una acción.
        </small>
        {error && <p role="alert">{error}</p>}
        {partial && <p role="status">Algunos resultados no están disponibles.</p>}
        {intent && <h3>Sugerencia de Saint</h3>}
        {suggested && (
          <Link to={suggested[2]} onClick={close}>
            {suggested[1]} →
          </Link>
        )}
        {intent &&
          !(intent === "ficha" && profile) &&
          !suggested &&
          intent !== "pendientes" &&
          !(context && command) && <p>No encontré una acción disponible en esta pantalla.</p>}
        {/pendiente|chat|conversacion/.test(hint) && counts && (
          <Link to="/bandeja?waiting=1" onClick={close}>
            {counts.waiting} esperan respuesta · {counts.open} abiertas
          </Link>
        )}
        {/hora|abierto|cerrado/.test(hint) && hours && (
          <p>{hours.open_now ? "Dentro del horario de atención" : "Fuera del horario de atención"}</p>
        )}
        {/agente|personalidad/.test(hint) && agent && (
          <p>
            {agent.name} · Versión {agent.version}
          </p>
        )}
        {/whatsapp|instagram|canal/.test(hint) && (
          <p>
            WhatsApp · {numbers?.some((n) => n.status === "open") ? "Conectado" : "Revisar conexión"} / Instagram ·{" "}
            {instagram?.some((n) => n.status === "open") ? "Conectado" : "Revisar conexión"}
          </p>
        )}
        {profile && (
          <>
            <h3>Este cliente · {profile.name || profile.phone}</h3>
            <Link to={"/clientes/" + profile.id} onClick={close}>
              Abrir ficha
            </Link>
            {profile.phone && (
              <Link to={"/historial?q=" + encodeURIComponent(profile.phone)} onClick={close}>
                Buscar conversaciones por teléfono
              </Link>
            )}
          </>
        )}
        {context && (
          <>
            <h3>Esta conversación · {contactName(context)}</h3>
            <div className="finder-pages">
              {actions
                .filter(([, , allowed]) => allowed)
                .sort(([a], [b]) => Number(b === intent) - Number(a === intent))
                .map(([key, label]) => (
                  <button type="button" data-action key={key} onClick={() => run(key)}>
                    {label}
                  </button>
                ))}
            </div>
          </>
        )}
        {!!customers.length && <h3>Clientes</h3>}
        {customers.map((c) => (
          <Link key={c.id} to={"/clientes/" + c.id} onClick={close}>
            {c.name || c.phone || "Cliente"} <small>{c.phone}</small>
          </Link>
        ))}
        {!!chats.length && <h3>Conversaciones</h3>}
        {chats.map((c) => (
          <Link key={c.id} to={(c.status === "closed" ? "/historial/" : "/bandeja/") + c.id} onClick={close}>
            {contactName(c)} <small>{previewText(c)}</small>
          </Link>
        ))}
        {Object.entries({
          "Trabajo diario": [
            "inicio",
            "conversaciones",
            "historial",
            "clientes",
            "embudos",
            "agenda",
            "soporte",
            "cotizaciones",
            "pedidos",
            "analiticas",
            "comentarios_ig",
          ],
          "Agente y automatización": [
            "agente",
            "personalidad",
            "contenido",
            "catalogo",
            "crear",
            "fuentes",
            "intenciones",
            "reglas",
            "seguimientos",
            "campanas",
            "calidad",
          ],
          "Negocio y cuenta": [
            "cuenta",
            "negocio",
            "horario",
            "whatsapp",
            "instagram",
            "equipo",
            "consumo",
            "ajustes",
            "admin",
          ],
        }).map(([group, keys]) => {
          const items = matches.filter(([key]) => keys.includes(key) && key !== intent);
          return items.length ? (
            <section key={group}>
              <h3>{group}</h3>
              <div className="finder-pages">
                {items.map(([key, label, to]) => (
                  <Link key={key} to={to} onClick={close}>
                    {label}
                  </Link>
                ))}
              </div>
            </section>
          ) : null;
        })}
        {q && !matches.length && !customers.length && !chats.length && (
          <p>Prueba con otro término o consulta a la IA.</p>
        )}
      </div>
    </Modal>
  );
}
