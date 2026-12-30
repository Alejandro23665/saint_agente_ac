import { api, query } from "./client";

export type IgCommentStatus = "pending" | "in_review" | "replied" | "ignored";
export type IgReplyType = "public" | "private";
export type IgReplyStatus = "sending" | "sent" | "failed";

export interface IgCommentReply {
  id: string;
  reply_type: IgReplyType;
  body: string;
  status: IgReplyStatus;
  external_reply_id: string | null;
  error_code: string | null;
  error_message: string | null;
  sent_by: string | null;
  sent_at: string | null;
  created_at: string;
}

export interface IgCommentEvent {
  id: string;
  event_type: string;
  actor_user_id: string | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface IgComment {
  id: string;
  channel_instance_id: string;
  account_username: string | null;
  external_comment_id: string;
  parent_comment_id: string | null;
  media_id: string | null;
  media_product_type: string | null;
  media_caption: string | null;
  media_permalink: string | null;
  author_ig_id: string | null;
  author_username: string | null;
  text: string;
  commented_at: string;
  status: IgCommentStatus;
  needs_attention: boolean;
  assigned_user_id: string | null;
  public_reply_count: number;
  private_reply_sent: boolean;
  can_public_reply: boolean;
  can_private_reply: boolean;
  private_reply_unavailable_reason: string | null;
  ai_draft_text: string | null;
  ai_draft_generated_at: string | null;
  ai_draft_sources: string[];
  last_error: string | null;
  created_at: string;
  updated_at: string;
}

export interface IgCommentDetail extends IgComment {
  replies: IgCommentReply[];
  events: IgCommentEvent[];
}

export const IG_COMMENT_STATUS_LABELS: Record<IgCommentStatus, string> = {
  pending: "Pendiente",
  in_review: "En revisión",
  replied: "Respondido",
  ignored: "Ignorado (interno)",
};

export const instagramCommentsApi = {
  list: (params?: {
    channel_instance_id?: string;
    status?: IgCommentStatus | "";
    needs_attention?: boolean;
    date_from?: string;
    date_to?: string;
  }) =>
    api<IgComment[]>(
      "/instagram/comments" +
        query({
          channel_instance_id: params?.channel_instance_id || undefined,
          status: params?.status || undefined,
          needs_attention: params?.needs_attention ? "true" : undefined,
          date_from: params?.date_from || undefined,
          date_to: params?.date_to || undefined,
        }),
    ),
  get: (id: string) => api<IgCommentDetail>(`/instagram/comments/${id}`),
  update: (
    id: string,
    body: { status?: IgCommentStatus; needs_attention?: boolean; assigned_user_id?: string | null },
  ) => api<IgCommentDetail>(`/instagram/comments/${id}`, { method: "PATCH", body }),
  aiDraft: (id: string) =>
    api<IgCommentDetail>(`/instagram/comments/${id}/ai-draft`, { method: "POST", body: {} }),
  sendPublicReply: (id: string, text: string, idempotency_key: string) =>
    api<IgCommentDetail>(`/instagram/comments/${id}/reply`, {
      method: "POST",
      body: { text, idempotency_key },
    }),
  sendPrivateReply: (id: string, text: string, idempotency_key: string) =>
    api<IgCommentDetail>(`/instagram/comments/${id}/private-reply`, {
      method: "POST",
      body: { text, idempotency_key },
    }),
};
