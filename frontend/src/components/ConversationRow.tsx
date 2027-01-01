import { DraftStatus } from "./ReplyDrafts";
import { Link } from "react-router-dom";

import type { Conversation } from "../api/types";
import { initials } from "../auth/session";
import { timeAgo } from "../lib/format";
import { contactName, previewText } from "../lib/inbox";
import { MODE, statusOf } from "../lib/status";
import { ChannelBadge } from "./ChannelBadge";
import { StatusPill } from "./Feedback";

/** Una conversación de la lista (bandeja o historial). `base` es /bandeja o /historial. */
export function ConversationRow({
  conversation: c,
  selected,
  search,
  base,
}: {
  conversation: Conversation;
  selected: boolean;
  search: string;
  base: string;
}) {
  const mode = statusOf(MODE, c.mode);
  return (
    <Link
      to={{ pathname: `${base}/${c.id}`, search }}
      className={selected ? "conv-row conv-row-selected" : "conv-row"}
      data-waiting={c.status === "open" && (c.needs_followup || c.waiting_reply) || undefined}
      aria-current={selected ? "true" : undefined}
    >
      <span className="avatar">{initials(contactName(c))}</span>
      <span className="conv-main">
        <span className="conv-top">
          <strong>{contactName(c)}</strong>
          {c.last_message_at && <time dateTime={c.last_message_at}>{timeAgo(c.last_message_at)}</time>}
        </span>
        <span className={c.waiting_reply ? "conv-preview conv-preview-waiting" : "conv-preview"}>{previewText(c)}</span>
        <span className="conv-tags">
          {c.status === "open" && !c.opted_out_at && <DraftStatus id={c.id}/>}
          <ChannelBadge channel={c.channel} />
          <StatusPill tone={mode.tone}>{mode.label}</StatusPill>
          {c.status === "closed" && <StatusPill tone="muted">Cerrada</StatusPill>}
          {c.needs_followup ? (
            <StatusPill tone="danger">Requiere atención</StatusPill>
          ) : (
            c.waiting_reply && <StatusPill tone="warn">Espera respuesta</StatusPill>
          )}
          {c.assigned && <span className="conv-assigned">Asignada a {c.assigned.name ?? "alguien del equipo"}</span>}
        </span>
      </span>
    </Link>
  );
}
