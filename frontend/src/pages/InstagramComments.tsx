import { useRef, FormEvent, useCallback, useEffect, useState } from "react";

import { ApiError } from "../api/client";
import {
  IG_COMMENT_STATUS_LABELS,
  IgComment,
  IgCommentDetail,
  IgCommentStatus,
  IgReplyType,
  instagramCommentsApi,
} from "../api/instagramComments";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { ContextSplit, SalesContextPanel } from "../components/SalesContextPanel";
import { useToast } from "../components/Toast";
import { useDashboard } from "../layout/dashboard";
import { dateTime } from "../lib/format";
import "./instagram-comments.css";

export function InstagramComments() {
  const { instagram } = useDashboard();
  const toast = useToast();

  const [accountFilter, setAccountFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState<IgCommentStatus | "">("");
  const [onlyAttention, setOnlyAttention] = useState(false);
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");

  const [comments, setComments] = useState<IgComment[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const detailRequest = useRef(0);
  const [detail, setDetail] = useState<IgCommentDetail | null>(null);
  const [replyMode, setReplyMode] = useState<IgReplyType>("public");
  const [replyText, setReplyText] = useState("");
  const [generatingDraft, setGeneratingDraft] = useState(false);
  const [sendingReply, setSendingReply] = useState(false);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await instagramCommentsApi.list({
        channel_instance_id: accountFilter || undefined,
        status: statusFilter,
        needs_attention: onlyAttention || undefined,
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
      });
      setComments(list);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "No pudimos cargar los comentarios");
    } finally {
      setLoading(false);
    }
  }, [accountFilter, statusFilter, onlyAttention, dateFrom, dateTo]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function openDetail(id: string) {
    if (generatingDraft || sendingReply) return;
    const request = ++detailRequest.current;
    setDetail(null);
    try {
      const d = await instagramCommentsApi.get(id);
      if (request !== detailRequest.current) return;
      setDetail(d);
      setReplyMode("public");
      setReplyText(d.ai_draft_text ?? "");
    } catch (err) {
      toast.show(err instanceof ApiError ? err.message : "No pudimos abrir el comentario");
    }
  }

  async function handleStatusChange(commentId: string, status: IgCommentStatus) {
    try {
      const updated = await instagramCommentsApi.update(commentId, { status });
      toast.show(`Estado actualizado a ${IG_COMMENT_STATUS_LABELS[status]}`);
      setDetail((current) => current?.id === commentId ? updated : current);
      await loadAll();
    } catch (err) {
      toast.show(err instanceof ApiError ? err.message : "No pudimos actualizar el estado");
    }
  }

  async function handleGenerateDraft() {
    if (!detail) return;
    setGeneratingDraft(true);
    try {
      const updated = await instagramCommentsApi.aiDraft(detail.id);
      setDetail(updated);
      if (updated.ai_draft_text) {
        setReplyText(updated.ai_draft_text);
      }
      toast.show("Borrador de IA listo para tu revisión (no se ha publicado)");
      await loadAll();
    } catch (err) {
      toast.show(err instanceof ApiError ? err.message : "No pudimos generar el borrador");
    } finally {
      setGeneratingDraft(false);
    }
  }

  async function handleSendReply(e: FormEvent) {
    e.preventDefault();
    if (!detail || !replyText.trim() || sendingReply) return;
    setSendingReply(true);
    const idem = `ui-${detail.id}-${replyMode}-${Date.now()}`;
    try {
      const updated =
        replyMode === "public"
          ? await instagramCommentsApi.sendPublicReply(detail.id, replyText.trim(), idem)
          : await instagramCommentsApi.sendPrivateReply(detail.id, replyText.trim(), idem);
      setDetail(updated);
      if (updated.last_error) {
        toast.show(`Meta rechazó el envío: ${updated.last_error}`);
      } else {
        setReplyText("");
        toast.show(
          replyMode === "public"
            ? "Respuesta pública confirmada por Instagram"
            : "Mensaje privado confirmado por Instagram",
        );
      }
      await loadAll();
    } catch (err) {
      toast.show(err instanceof ApiError ? err.message : "No pudimos enviar la respuesta");
    } finally {
      setSendingReply(false);
    }
  }

  return (
    <main className="igc-page">
      <header className="igc-header">
        <h1>Comentarios de Instagram</h1>
        <p>
          Revisa comentarios de tus publicaciones, genera borradores con IA para revisión humana y
          responde públicamente o por mensaje privado cuando Meta lo permita.
        </p>
      </header>

      {error && (
        <Alert kind="error" title="No pudimos cargar los comentarios">
          {error}
        </Alert>
      )}

      <ContextSplit context={detail ? (
        <SalesContextPanel key={detail.id} icon="instagram" focusOnOpen
          title={`Comentario de ${detail.author_username ? `@${detail.author_username}` : "usuario"}`}
          onClose={generatingDraft || sendingReply ? undefined : () => { detailRequest.current++; setDetail(null); }}
        >
          <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            <div className="igc-body">{detail.text}</div>

            <div className="igc-meta">
              <span>Cuenta: {detail.account_username || "No disponible"}</span>
              <span>
                Contexto de publicación: {detail.media_caption || "No disponible en la API"}
              </span>
            </div>

            <div className="igc-actions">
              <label style={{ fontSize: "0.86rem", fontWeight: 600 }}>Estado interno:</label>
              <select
                aria-label="Cambiar estado interno"
                value={detail.status}
                onChange={(e) =>
                  void handleStatusChange(detail.id, e.target.value as IgCommentStatus)
                }
                style={{
                  padding: "6px 10px",
                  borderRadius: 8,
                  border: "1px solid var(--border)",
                  background: "var(--bg)",
                  color: "var(--text)",
                }}
              >
                <option value="pending">Pendiente</option>
                <option value="in_review">En revisión</option>
                <option value="replied">Respondido</option>
                <option value="ignored">Ignorado (solo interno, no oculta en IG)</option>
              </select>
            </div>

            <form onSubmit={handleSendReply} className="igc-reply-box">
              <div className="igc-mode-tabs">
                <button
                  type="button"
                  className={`igc-mode-tab ${replyMode === "public" ? "active-public" : ""}`}
                  onClick={() => setReplyMode("public")}
                >
                  Respuesta pública (comentario)
                </button>
                {detail.can_private_reply && (
                  <button
                    type="button"
                    className={`igc-mode-tab ${replyMode === "private" ? "active-private" : ""}`}
                    onClick={() => setReplyMode("private")}
                  >
                    Mensaje privado (DM)
                  </button>
                )}
              </div>

              {!detail.can_private_reply && detail.private_reply_unavailable_reason && (
                <small style={{ color: "var(--muted)" }}>
                  Respuesta privada no disponible: {detail.private_reply_unavailable_reason}.
                </small>
              )}

              <textarea
                aria-label="Texto de respuesta"
                rows={3}
                required
                value={replyText}
                onChange={(e) => setReplyText(e.target.value)}
                placeholder={
                  replyMode === "public"
                    ? "Escribe una respuesta pública al comentario..."
                    : "Escribe un único mensaje privado (DM) al autor..."
                }
              />

              <div className="igc-actions" style={{ justifyContent: "space-between" }}>
                <Button
                  type="button"
                  variant="secondary"
                  disabled={generatingDraft}
                  onClick={() => void handleGenerateDraft()}
                >
                  {generatingDraft ? "Generando borrador..." : "Sugerir borrador IA"}
                </Button>
                <Button
                  type="submit"
                  disabled={
                    sendingReply ||
                    (replyMode === "public" && !detail.can_public_reply) ||
                    (replyMode === "private" && !detail.can_private_reply)
                  }
                >
                  {sendingReply
                    ? "Enviando..."
                    : replyMode === "public"
                      ? "Publicar respuesta"
                      : "Enviar mensaje privado"}
                </Button>
              </div>
            </form>

            {detail.replies.length > 0 && (
              <div>
                <strong>Respuestas registradas</strong>
                <div className="igc-list" style={{ marginTop: 6 }}>
                  {detail.replies.map((r) => (
                    <div key={r.id} className="igc-body" style={{ fontSize: "0.86rem" }}>
                      <div className="igc-title" style={{ marginBottom: 4 }}>
                        <span
                          className={`igc-pill ${r.reply_type === "private" ? "igc-pill--private" : ""}`}
                        >
                          {r.reply_type === "public" ? "Respuesta pública" : "Mensaje privado (DM)"}
                        </span>
                        <span className="igc-pill">
                          {r.status === "sent"
                            ? "Confirmada por Meta"
                            : r.status === "failed"
                              ? "Error"
                              : "Enviando"}
                        </span>
                      </div>
                      <div>{r.body}</div>
                      {r.error_message && (
                        <small style={{ color: "#b91c1c" }}>Error: {r.error_message}</small>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </SalesContextPanel>
      ) : <SalesContextPanel title="Contexto de publicación" icon="instagram"><p>Selecciona un comentario para consultar la publicación, revisar respuestas y preparar un borrador.</p></SalesContextPanel>}>
      <div className="igc-filters">
        <select
          aria-label="Filtrar por cuenta de Instagram"
          value={accountFilter}
          onChange={(e) => setAccountFilter(e.target.value)}
        >
          <option value="">Todas las cuentas</option>
          {(instagram ?? []).map((acc) => (
            <option key={acc.id} value={acc.id}>
              {acc.username ? `@${acc.username}` : acc.id}
            </option>
          ))}
        </select>

        <select
          aria-label="Filtrar por estado"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value as IgCommentStatus | "")}
        >
          <option value="">Todos los estados</option>
          <option value="pending">Pendiente</option>
          <option value="in_review">En revisión</option>
          <option value="replied">Respondido</option>
          <option value="ignored">Ignorado (interno)</option>
        </select>

        <input
          type="date"
          aria-label="Desde"
          value={dateFrom}
          onChange={(e) => setDateFrom(e.target.value)}
        />
        <input
          type="date"
          aria-label="Hasta"
          value={dateTo}
          onChange={(e) => setDateTo(e.target.value)}
        />

        <label style={{ display: "flex", gap: 6, alignItems: "center", fontSize: "0.88rem" }}>
          <input
            type="checkbox"
            checked={onlyAttention}
            onChange={(e) => setOnlyAttention(e.target.checked)}
          />
          Requiere atención
        </label>
      </div>

      {loading ? (
        <div className="igc-empty">Cargando comentarios de Instagram...</div>
      ) : comments.length === 0 ? (
        <div className="igc-empty">
          No hay comentarios de Instagram para los filtros actuales. Asegúrate de tener el permiso{" "}
          <code>instagram_business_manage_comments</code> / <code>instagram_manage_comments</code> y
          el campo <code>comments</code> suscrito en tu app de Meta.
        </div>
      ) : (
        <div className="igc-list">
          {comments.map((c) => (
            <article key={c.id} className="igc-card">
              <div className="igc-top">
                <div className="igc-title">
                  <strong>{c.author_username ? `@${c.author_username}` : "Autor no disponible"}</strong>
                  <span className={`igc-pill igc-pill--${c.status}`}>
                    {IG_COMMENT_STATUS_LABELS[c.status]}
                  </span>
                  {c.account_username && <span className="igc-pill">{c.account_username}</span>}
                  {c.private_reply_sent && (
                    <span className="igc-pill igc-pill--private">DM privado enviado</span>
                  )}
                </div>
                <div className="igc-actions">
                  <Button variant="secondary" aria-expanded={detail?.id === c.id} disabled={generatingDraft || sendingReply} onClick={() => void openDetail(c.id)}>
                    Gestionar y responder
                  </Button>
                  {c.status !== "ignored" && (
                    <Button
                      variant="ghost"
                      onClick={() => void handleStatusChange(c.id, "ignored")}
                    >
                      Ignorar (interno)
                    </Button>
                  )}
                </div>
              </div>

              <div className="igc-body">{c.text}</div>

              <div className="igc-meta">
                <span>Fecha: {dateTime(c.commented_at)}</span>
                <span>
                  Publicación:{" "}
                  {c.media_permalink ? (
                    <a href={c.media_permalink} target="_blank" rel="noreferrer">
                      Ver publicación ({c.media_product_type || "IG"})
                    </a>
                  ) : c.media_id ? (
                    `ID ${c.media_id} (${c.media_product_type || "sin enlace"})`
                  ) : (
                    "No disponible"
                  )}
                </span>
                <span>Respuestas públicas: {c.public_reply_count}</span>
              </div>

              {c.last_error && (
                <Alert kind="error" title="Último error de Meta">
                  {c.last_error}
                </Alert>
              )}
            </article>
          ))}
        </div>
      )}


      </ContextSplit>
    </main>
  );
}
