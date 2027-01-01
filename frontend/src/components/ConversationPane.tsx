/**
 * La conversación elegida en la bandeja: quién es, quién la atiende, los mensajes, la caja
 * para contestar y el panel derecho desplegable con los datos del cliente.
 * Acciones: tomarla (el agente IA deja de contestar), devolverla al agente,
 * asignarla (dueño y administrador) y cerrarla. Se pone al día sola con los avisos de /events.
 */
import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { ApiError } from "../api/client";
import { agentApi } from "../api/agent";
import { remember, useSpace } from "../simple/Workspace";
import { inboxApi } from "../api/inbox";
import { initials, useAuth, useRole } from "../auth/session";
import { useDashboard, useDashboardRefresh, useEvents } from "../layout/dashboard";
import { dateTime, phone as formatPhone, timeAgo } from "../lib/format";
import { CHANNEL_LABEL, contactName } from "../lib/inbox";
import { MODE, statusOf } from "../lib/status";
import { errorText, useResource } from "../lib/useResource";
import { useMessages } from "../lib/useMessages";
import { Alert } from "./Alert";
import { AssignDialog } from "./AssignDialog";
import { Button } from "./Button";
import { ChannelBadge } from "./ChannelBadge";
import { Composer } from "./Composer";
import { ConfirmDialog } from "./ConfirmDialog";
import { Spinner, StatusPill } from "./Feedback";
import { Icon } from "./Icon";
import { MessageThread } from "./MessageThread";
import { Modal } from "./Modal";
import { ConversationInsights } from "./ConversationInsights";
import { useToast } from "./Toast";

const CustomerProfile = lazy(() =>
  import("./CustomerProfile").then((module) => ({ default: module.CustomerProfile })),
);
const OpportunityCreateModal = lazy(() =>
  import("./OpportunityModal").then((module) => ({ default: module.OpportunityCreateModal })),
);

type Dialog = "take" | "release" | "draft" | "assign" | "close" | "customer" | "opportunity" | null;

export function ConversationPane({ id, backTo }: { id: string; backTo: string }) {
  const { session } = useAuth();
  const { tenant } = useDashboard();
  const allowDraft = tenant?.subscription?.bot_allowed !== false;
  const { canEdit } = useRole();
  const toast = useToast();
  const refreshDashboard = useDashboardRefresh();
  const conversation = useResource(() => inboxApi.get(id), [id]);
  const thread = useMessages(id);
  const [dialog, setDialog] = useState<Dialog>(null);
  const [acting, setActing] = useState<string | null>(null);
  const [infoOpen, setInfoOpen] = useState(() =>
    typeof window !== "undefined" ? window.innerWidth >= 1280 : false,
  );
  const { scope } = useSpace();
  const back = useRef<HTMLAnchorElement>(null);
  useEffect(() => {
    if (window.innerWidth <= 860) back.current?.focus({ preventScroll:true });
  }, [id]);
  const [analysis, setAnalysis] = useState(false);
  const [suggestion, setSuggestion] = useState("");
  useEffect(() => {
    let wide = window.innerWidth > 1200;
    const resize = () => {
      if (wide && window.innerWidth <= 1200) setInfoOpen(false);
      wide = window.innerWidth > 1200;
    };
    window.addEventListener("resize", resize);
    return () => window.removeEventListener("resize", resize);
  }, []);
  const me = session?.user.id ?? "";
  const c = conversation.data;

  useEffect(() => {
    if (c?.id === id && c.status === "open" && backTo.startsWith("/bandeja")) remember(scope + "last", id);
  }, [c, id, scope, backTo]);
  useEffect(() => {
    function command(event: Event) {
      const detail = (event as CustomEvent).detail;
      if (!c || detail.id !== id) return;
      if (detail.key === "resumen") {
        setAnalysis(true);
        setInfoOpen(true);
      }
      if (detail.key === "ficha" && !c.contact.is_group) setDialog("customer");
      if (detail.key === "oportunidad" && !c.contact.is_group) setDialog("opportunity");
      if (c.status !== "open" || acting) return;
      if (detail.key === "asignar" && canEdit) setDialog("assign");
      if (detail.key === "cerrar") setDialog("close");
      if (detail.key === "tomar") setDialog("take");
      if (detail.key === "devolver") setDialog("release");
      if (detail.key === "borrador" && allowDraft && !c.opted_out_at) setDialog("draft");
    }
    window.addEventListener("saint:action", command);
    return () => window.removeEventListener("saint:action", command);
  }, [c, id, canEdit, acting, allowDraft]);

  useEffect(() => {
    if (!infoOpen || window.innerWidth > 1200) return;
    const previous = document.activeElement as HTMLElement | null;
    document.querySelector<HTMLButtonElement>(".pane-info-head .btn-icon")?.focus();
    function escape(event: KeyboardEvent) {
      if (event.key === "Escape" && !document.querySelector('[role="dialog"]')) setInfoOpen(false);
    }
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("keydown", escape);
      previous?.focus();
    };
  }, [infoOpen]);
  async function refreshAll() {
    await Promise.all([conversation.reload(), thread.reload()]);
    refreshDashboard(["counts"]);
  }

  useEvents(["conversation.changed"], (event) => {
    if (!event.conversation_id || event.conversation_id === id) void refreshAll();
  });
  // inbox.changed: por ejemplo un mensaje que pasó a enviado o entregado. "ready": al reconectar.
  useEvents(["inbox.changed", "ready"], () => void refreshAll());

  async function act(name: string, run: () => Promise<unknown>, done: string) {
    setActing(name);
    try {
      await run();
      toast.success(done);
      await refreshAll();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setActing(null);
    }
  }

  async function send(text: string) {
    try {
      await inboxApi.reply(id, text);
    } catch (e) {
      toast.error(errorText(e));
      throw e;
    }
    await refreshAll();
  }

  const open = c?.status === "open";
  const mine = c?.assigned?.user_id === me;
  const showTake = open && !(c?.mode === "human" && mine);
  const showRelease = open && c?.mode !== "bot";

  return (
    <div className="pane-layout" data-info-open={infoOpen ? "true" : "false"}>
      <section className="pane" aria-label="Conversación">
        <div className="pane-mobile-bar">
          <Link ref={back} state={{ showList: true }} to={backTo} className="pane-back">
            <Icon name="arrowLeft" size={16} /> Volver a la lista
          </Link>
          {c && (
            <button
              type="button"
              className="btn btn-small btn-secondary pane-info-mobile-toggle"
              aria-label="Información del cliente"
              aria-expanded={infoOpen}
              onClick={() => setInfoOpen((v) => !v)}
            >
              <Icon name="panelRight" size={18} />
              Detalles
            </button>
          )}
        </div>

        {conversation.loading && (
          <div className="center-box">
            <Spinner label="Cargando la conversación" size={28} />
          </div>
        )}
        {conversation.error && !c && (
          <div className="pane-pad">
            <Alert kind="error" title="No pudimos abrir la conversación">
              {conversation.error}
            </Alert>
          </div>
        )}

        {c && (
          <>
            <div className="pane-context" data-handler={open ? c.mode : "closed"}>
              <header className="pane-head">
                <span className="avatar">{initials(contactName(c))}</span>
                <div className="pane-title">
                  <h2 title={contactName(c)}>{contactName(c)}</h2>
                  <small>
                    {c.channel === "instagram"
                      ? `Instagram${c.number_phone ? ` · ${c.number_phone}` : ""}`
                      : `${c.contact.phone ? formatPhone(c.contact.phone) : "Sin teléfono"}${c.number_phone ? ` · por ${formatPhone(c.number_phone)}` : ""}`}
                  </small>
                </div>
                <div className="pane-head-badges">
                  <StatusPill tone={statusOf(MODE, c.mode).tone} dot>
                    {statusOf(MODE, c.mode).label}
                  </StatusPill>
                  {!open && <StatusPill tone="muted">Cerrada</StatusPill>}
                  <button
                    type="button"
                    className={
                      infoOpen
                        ? "btn btn-small btn-secondary pane-info-toggle active"
                        : "btn btn-small btn-secondary pane-info-toggle"
                    }
                    aria-label="Información del cliente"
                    aria-expanded={infoOpen}
                    title={infoOpen ? "Ocultar información del cliente" : "Ver información del cliente"}
                    onClick={() => setInfoOpen((v) => !v)}
                  >
                    <Icon name="panelRight" size={18} />
                    Detalles
                  </button>
                </div>
              </header>

              <div className="pane-sub">
                <p className="muted">
                  {!open
                    ? "Esta conversación está cerrada."
                    : c.mode === "bot"
                      ? "La atiende el agente IA."
                      : c.assigned
                        ? mine
                          ? "La atiendes tú."
                          : `La atiende ${c.assigned.name ?? "alguien del equipo"}.`
                        : "La atiende una persona, sin asignar."}{" "}
                  {c.last_message_at ? `Último mensaje ${timeAgo(c.last_message_at)}.` : ""}
                </p>
                {open && (
                  <div className="pane-actions" role="group" aria-label="Gestionar conversación">
                    {showTake && (
                      <Button
                        small
                        title="Pausar al agente IA y atender personalmente"
                        onClick={() => void act("take", () => inboxApi.take(id), "Tomaste la conversación")}
                        busy={acting === "take"}
                        disabled={acting !== null}
                      >
                        Tomar
                      </Button>
                    )}
                    {showRelease && (
                      <Button
                        small
                        variant="secondary"
                        onClick={() =>
                          void act("release", () => inboxApi.release(id), "La conversación volvió al agente IA")
                        }
                        busy={acting === "release"}
                        disabled={acting !== null}
                      >
                        Devolver al agente
                      </Button>
                    )}
                    {canEdit && (
                      <Button
                        small
                        variant="secondary"
                        onClick={() => setDialog("assign")}
                        disabled={acting !== null}
                      >
                        Asignar
                      </Button>
                    )}
                    <Button
                      small
                      variant="ghost"
                      className="danger-text"
                      onClick={() => setDialog("close")}
                      disabled={acting !== null}
                    >
                      Cerrar
                    </Button>
                  </div>
                )}
              </div>

              {open && c.needs_followup && (
                <div className="pane-pad" style={{ paddingBottom: 0 }}>
                  <Alert kind="warn" title="Requiere atención humana">
                    {c.handoff_note
                      ? `Motivo: ${c.handoff_note}`
                      : "El agente IA derivó esta conversación o llegó fuera de horario. Responde o tómala para atender al cliente."}
                  </Alert>
                </div>
              )}
            </div>

            <MessageThread key={c.id} list={thread} conversationId={c.id} />

            {c.opted_out_at ? (
              <p className="composer-closed">El contacto solicitó dejar de recibir mensajes por este canal.</p>
            ) : open ? (
              <Composer
                id={id}
                prepare={allowDraft ? () => setDialog("draft") : undefined}
                suggestion={suggestion}
                clearSuggestion={() => setSuggestion("")}
                botActive={c.mode === "bot"}
                onSend={send}
              />
            ) : (
              <p className="composer-closed">Si el cliente vuelve a escribir, se abre una conversación nueva.</p>
            )}
          </>
        )}

        {dialog === "draft" && open && allowDraft && !c?.opted_out_at && (
          <ConfirmDialog
            title="Preparar respuesta con IA"
            confirmLabel="Generar borrador"
            onClose={() => setDialog(null)}
            onConfirm={async () => {
              const messages = thread.messages
                .filter((m) => m.text && m.sender_type !== "system")
                .slice(-12)
                .map((m) => ({
                  role: m.direction === "inbound" ? ("user" as const) : ("assistant" as const),
                  content: m.text!.slice(0, 2000),
                }));
              if (messages.at(-1)?.role !== "user")
                throw new ApiError(422, "Para generar un borrador, el último mensaje de texto debe ser del cliente.");
              const result = await agentApi.simulate(messages);
              if (result.handoff || !result.reply) throw new ApiError(422, "Saint recomienda que una persona atienda esta consulta.");
              setSuggestion(result.reply);
            }}
          >
            Se compartirán hasta 12 mensajes de texto con el modelo del negocio. Podrás revisar la propuesta antes
            de enviarla.
          </ConfirmDialog>
        )}
        {(dialog === "take" || dialog === "release") && open && (
          <ConfirmDialog
            title={dialog === "take" ? "Tomar conversación" : "Devolver al agente"}
            confirmLabel="Confirmar"
            onClose={() => setDialog(null)}
            onConfirm={async () => {
              if (dialog === "take") await inboxApi.take(id);
              else await inboxApi.release(id);
              await refreshAll();
            }}
          >
            {dialog === "take"
              ? "El agente dejará de responder y tú atenderás a este cliente."
              : "El agente volverá a responder y se quitará la asignación."}
          </ConfirmDialog>
        )}
        {dialog === "assign" && c && (
          <AssignDialog
            currentUserId={c.assigned?.user_id ?? null}
            onClose={() => setDialog(null)}
            onAssign={async (userId) => {
              await inboxApi.assign(id, userId);
              toast.success(userId ? "Conversación asignada" : "La conversación quedó sin asignar");
              await refreshAll();
            }}
          />
        )}
        {dialog === "close" && (
          <ConfirmDialog
            title="Cerrar la conversación"
            confirmLabel="Cerrar conversación"
            onClose={() => setDialog(null)}
            onConfirm={async () => {
              await inboxApi.close(id);
              toast.success("Conversación cerrada");
              await refreshAll();
            }}
          >
            Sale de las abiertas. Si el cliente vuelve a escribir, se abre una conversación nueva. La puedes seguir
            viendo en "Cerradas".
          </ConfirmDialog>
        )}
        {dialog === "customer" && c && (
          <Modal title="Ficha del cliente" wide onClose={() => setDialog(null)}>
            <Suspense fallback={<Spinner label="Cargando ficha del cliente" />}>
              <CustomerProfile key={c.contact.id} id={c.contact.id} onSaved={() => void refreshAll()} />
            </Suspense>
          </Modal>
        )}
        {dialog === "opportunity" && c && (
          <Suspense fallback={<Spinner label="Cargando embudos" />}>
            <OpportunityCreateModal
              contactId={c.contact.id}
              conversationId={c.id}
              defaultOrigin={c.channel === "instagram" ? "instagram" : "whatsapp"}
              onClose={() => setDialog(null)}
              onSaved={() => {
                setDialog(null);
                toast.success("Oportunidad creada en el embudo");
              }}
            />
          </Suspense>
        )}
      </section>

      {c && infoOpen && (
        <aside className="pane-info" aria-label="Información del cliente">
          <div className="pane-info-head">
            <div className="work-links">
              <button aria-pressed={!analysis} onClick={() => setAnalysis(false)}>
                Cliente
              </button>
              <button aria-pressed={analysis} onClick={() => setAnalysis(true)}>
                Análisis IA
              </button>
            </div>
            <button
              type="button"
              className="btn-icon"
              aria-label="Cerrar panel de información"
              onClick={() => setInfoOpen(false)}
            >
              <Icon name="close" size={16} />
            </button>
          </div>

          <div className="pane-info-body">
            {analysis ? (
              c.intelligence || c.analysis_pending ? (
                <ConversationInsights key={c.id} conversation={c} />
              ) : (
                <p className="muted">Esta conversación aún no tiene análisis.</p>
              )
            ) : (
              <>
                <div className="pane-info-profile">
                  <span className="avatar avatar-sm">{initials(contactName(c))}</span>
                  <div className="pane-info-identity">
                    <strong>{contactName(c)}</strong>
                    <small>
                      {c.channel === "instagram"
                        ? (c.contact.name ?? "Contacto de Instagram")
                        : c.contact.phone
                          ? formatPhone(c.contact.phone)
                          : "Sin teléfono"}
                    </small>
                  </div>
                  <ChannelBadge channel={c.channel} />
                </div>

                {!c.contact.is_group && (
                  <div className="contact-actions">
                    <Button small variant="secondary" icon="team" onClick={() => setDialog("customer")}>
                      Abrir ficha del cliente
                    </Button>
                    <Link className="btn btn-secondary btn-small" to={"/pedidos?cliente=" + c.contact.id}><Icon name="package" /> Ver pedidos</Link>
                    <Link className="btn btn-secondary btn-small" to={`/soporte?cliente=${c.contact.id}&conversacion=${c.id}`}>
                      <Icon name="help" /> Casos de soporte
                    </Link>
                    <Link className="btn btn-secondary btn-small" to={`/agenda?cliente=${c.contact.id}&conversacion=${c.id}`}>
                      <Icon name="calendar" /> Citas
                    </Link>
                    <Button small variant="secondary" icon="plus" onClick={() => setDialog("opportunity")}>
                      Nueva oportunidad
                    </Button>
                  </div>
                )}

                <details className="pane-info-record">
                  <summary>Conversación</summary>
                  <dl className="kv-list">
                    <div>
                      <dt>Estado</dt>
                      <dd>
                        <StatusPill tone={open ? "success" : "muted"} dot>
                          {open ? "Abierta" : "Cerrada"}
                        </StatusPill>
                      </dd>
                    </div>
                    <div>
                      <dt>Atención</dt>
                      <dd>{statusOf(MODE, c.mode).label}</dd>
                    </div>
                    <div>
                      <dt>Respuesta</dt>
                      <dd>{c.waiting_reply ? "Esperando respuesta" : "Al día"}</dd>
                    </div>
                    <div>
                      <dt>Asignado a</dt>
                      <dd>{c.assigned ? (c.assigned.name ?? "Equipo") : "Sin asignar"}</dd>
                    </div>
                  </dl>
                </details>

                <details className="pane-info-record">
                  <summary>Canal y actividad</summary>
                  <dl className="kv-list">
                    <div>
                      <dt>Origen</dt>
                      <dd>{CHANNEL_LABEL[c.channel]}</dd>
                    </div>
                    {c.number_phone && (
                      <div>
                        <dt>{c.channel === "instagram" ? "Cuenta" : "Línea"}</dt>
                        <dd>{c.channel === "instagram" ? c.number_phone : formatPhone(c.number_phone)}</dd>
                      </div>
                    )}
                    <div>
                      <dt>Iniciada</dt>
                      <dd>{dateTime(c.created_at)}</dd>
                    </div>
                    {c.last_message_at && (
                      <div>
                        <dt>Último mensaje</dt>
                        <dd>{timeAgo(c.last_message_at)}</dd>
                      </div>
                    )}
                    <div>
                      <dt>Mensajes visibles</dt>
                      <dd>{thread.messages.length}</dd>
                    </div>
                  </dl>
                </details>
              </>
            )}
          </div>
        </aside>
      )}
    </div>
  );
}
