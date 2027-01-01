// Lo que devuelve la API (ver backend/app/api/*.py). Los nombres siguen a los del backend.

export type Role = "owner" | "admin" | "agent";

// --- Sesión (/auth) ---

export interface Tenant {
  id: string;
  name: string;
  slug: string;
  role: Role;
}

export interface User {
  id: string;
  email: string;
  full_name: string;
  is_platform_admin: boolean;
}

export interface Session {
  access_token: string;
  expires_at: string;
  user: User;
  tenants: Tenant[];
  active_tenant: Tenant | null;
}

export interface InvitationPreview {
  tenant_name: string;
  email: string;
  role: Role;
  expires_at: string;
  has_account: boolean; // true: entra con su contraseña de siempre
}

export interface AcceptInvitationIn {
  token: string;
  password: string;
  full_name?: string | null;
  remember?: boolean;
}

// --- Registro público de un negocio nuevo (/auth/registration y /registration) ---

export type PaymentKind =
  | "pago_movil"
  | "transferencia"
  | "zelle"
  | "efectivo_usd"
  | "efectivo_bs"
  | "punto_venta"
  | "binance"
  | "paypal"
  | "otro";

export type DeliveryKind = "delivery" | "retiro" | "consumo" | "otro";

export interface PaymentMethod {
  kind: PaymentKind;
  label: string | null; // "Nombre visible"
  details: string | null; // "Datos para pagar"
}

export interface DeliveryMethod {
  kind: DeliveryKind;
  name: string;
  details: string | null;
  cost: number | null;
}

export interface AccountIn {
  email: string;
  password: string;
  full_name: string;
  remember?: boolean;
}

export interface BusinessIn {
  business_name: string;
  business_type?: string | null;
  description?: string | null;
}

export interface BusinessLocationIn {
  location: {
    address?: string | null;
    city?: string | null;
    state?: string | null;
    country_code: string;
    timezone: string;
    lat?: number | null;
    lng?: number | null;
    place_id?: string | null;
  };
}

export interface BusinessCommercialIn {
  business_hours: HoursIn;
  payment_methods?: PaymentMethod[];
  delivery_methods?: DeliveryMethod[];
}

export type SubscriptionStatus = "demo" | "active" | "suspended";

export type EffectiveSubscriptionStatus =
  | "active"
  | "demo"
  | "demo_expired"
  | "demo_limit_reached"
  | "past_due"
  | "suspended"
  | "blocked";

export interface SubscriptionInfo {
  effective_status: EffectiveSubscriptionStatus;
  subscription_status: SubscriptionStatus;
  bot_allowed: boolean;
  plan: string | null;
  trial_ends_at: string | null;
  paid_until: string | null;
  days_left: number | null;
  ai_replies_used: number;
  demo_ai_limit: number;
  billing_contact_url: string | null;
}

export interface AdminTenant {
  id: string;
  name: string;
  slug: string;
  business_type: string | null;
  country_code: string;
  timezone: string;
  is_active: boolean;
  subscription_status: SubscriptionStatus;
  effective_status: EffectiveSubscriptionStatus;
  bot_allowed: boolean;
  plan: string | null;
  trial_ends_at: string | null;
  paid_until: string | null;
  days_left: number | null;
  demo_ai_limit: number;
  ai_replies_total: number;
  whatsapp_connected: number;
  instagram_connected: number;
  owner_name: string | null;
  owner_email: string | null;
  admin_notes: string | null;
  created_at: string;
}

export interface AdminTenantUpdateIn {
  subscription_status: SubscriptionStatus;
  plan?: string | null;
  trial_ends_at?: string | null;
  paid_until?: string | null;
  demo_ai_limit: number;
  is_active: boolean;
  admin_notes?: string | null;
}

export interface AdminUser {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  is_platform_admin: boolean;
  last_login_at: string | null;
  created_at: string;
  tenant_names: string;
}

export interface ResetPasswordResult {
  email: string;
  temporary_password: string;
}

export interface AddSuperadminResult {
  user_id: string;
  email: string;
  full_name: string;
  created: boolean;
  temporary_password: string | null;
}

// --- Negocio, miembros e invitaciones (/tenant) ---

export interface TenantDetail {
  id: string;
  name: string;
  slug: string;
  country_code: string;
  timezone: string;
  business_type: string | null;
  description: string | null;
  address: string | null;
  city: string | null;
  state: string | null;
  payment_methods?: PaymentMethod[];
  delivery_methods?: DeliveryMethod[];
  my_role: Role;
  can_edit: boolean;
  can_manage_members: boolean;
  subscription?: SubscriptionInfo | null;
}

export interface TenantUpdateIn {
  name?: string;
  country_code?: string;
  timezone?: string;
  business_type?: string;
  description?: string;
  address?: string;
  city?: string;
  state?: string;
  payment_methods?: PaymentMethod[];
  delivery_methods?: DeliveryMethod[];
}

export interface Member {
  user_id: string;
  email: string;
  full_name: string;
  role: Role;
  joined_at: string;
  last_login_at: string | null;
  is_me: boolean;
}

export interface Invitation {
  id: string;
  email: string;
  role: Role;
  expires_at: string;
  created_at: string;
  expired: boolean;
}

export interface NewInvitation extends Invitation {
  link: string; // se muestra una sola vez
}

// --- Números de WhatsApp (/numbers) ---

export type NumberStatus = "created" | "qr_pending" | "open" | "connecting" | "close" | "banned";

export interface WhatsappNumber {
  id: string;
  phone: string | null;
  status: NumberStatus;
  groups_enabled: boolean;
  last_connected_at: string | null;
  created_at: string;
}

export interface Qr {
  image: string | null; // data:image/png;base64,...
  pairing_code: string | null; // 8 letras para vincular sin cámara
}

export interface NumberWithQr {
  number: WhatsappNumber;
  qr: Qr | null; // null: ya está conectado
}

// --- Bandeja (/conversations) ---

export type ConversationMode = "bot" | "human" | "paused";
export type ConversationStatus = "open" | "closed";

// GET /conversations/counts: sobre todas las conversaciones abiertas del negocio.
export interface InboxCounts {
  open: number;
  waiting: number; // el cliente espera respuesta
  human: number; // las atiende una persona
  mine: number; // asignadas a quien mira
}

export interface ConversationIntelligence {
  intent_label: string;
  intent_confidence: number | null;
  sentiment: "positive" | "neutral" | "negative";
  sentiment_confidence: number | null;
  summary: string;
  needs: string[];
  open_questions: string[];
  opportunities: string[];
  escalation_signals: string[];
  automated_detected: boolean;
  source: "model" | "signals";
  updated_at: string;
}

export interface IntentCategory {
  id: string;
  label: string;
  enabled: boolean;
  description?: string;
  example?: string;
}

export type CustomIntentInput = Required<Omit<IntentCategory, "id">>;

export interface IntentSettings {
  categories: IntentCategory[];
  can_edit: boolean;
  removed?: string[];
}

export interface Conversation {
  intelligence?: ConversationIntelligence | null;
  analysis_pending?: boolean;
  opted_out_at?: string | null;
  id: string;
  status: ConversationStatus;
  mode: ConversationMode;
  contact: { id: string; name: string | null; phone: string | null; is_group?: boolean };
  number_id: string;
  number_phone: string | null;
  assigned: { user_id: string; name: string | null } | null;
  last_message: { text: string | null; direction: MessageDirection } | null;
  last_message_at: string | null;
  waiting_reply: boolean;
  needs_followup?: boolean;
  handoff_note?: string | null;
  created_at: string;
  channel: Channel;
}

export type Channel = "whatsapp" | "instagram";

export interface InstagramAccount {
  id: string;
  username: string | null; // "@usuario"
  status: NumberStatus;
  connected_at: string | null;
  token_expires_at: string | null;
  connect_method: "instagram" | "facebook" | "unified";
}

export interface InstagramPageChoice {
  page_id: string;
  page_name: string;
  ig_username: string; // "@usuario"
}

export interface ConversationFilters {
  waiting?: boolean;
  status?: ConversationStatus | "all";
  channel?: Channel;
  in_messages?: boolean;
  date_from?: string; // AAAA-MM-DD, día del negocio
  date_to?: string;
  mode?: ConversationMode;
  mine?: boolean;
  number_id?: string;
  q?: string;
  before?: string;
  limit?: number;
}

export type MessageDirection = "inbound" | "outbound";
export type SenderType = "contact" | "bot" | "human_panel" | "human_phone" | "system";
export type MessageStatus = "received" | "queued" | "sending" | "sent" | "delivered" | "read" | "failed";

export interface Message {
  id: string;
  direction: MessageDirection;
  sender_type: SenderType;
  sender_name: string | null;
  content_type: string; // text | audio | image | video | document | sticker | location...
  text: string | null;
  transcript: string | null;
  transcription_status?: "none" | "pending" | "processing" | "done" | "failed";
  audio_available?: boolean;
  image_available?: boolean;
  media_error?: string | null;
  media_retry_available?: boolean;
  status: MessageStatus;
  error: string | null;
  created_at: string;
}

// --- Agente y horario (/agent, /hours) ---

export type AgentTone = "profesional" | "amigable" | "formal" | "directo" | "entusiasta";

export interface Agent {
  id?: string;
  name: string;
  instructions: string;
  tone?: AgentTone;
  use_emojis?: boolean;
  rules?: string;
  handoff_instructions?: string;
  model: string;
  version: number;
  is_active?: boolean;
  updated_at: string;
  can_edit: boolean;
}

export interface AgentUpdateIn {
  name?: string;
  instructions?: string;
  tone?: AgentTone;
  use_emojis?: boolean;
  rules?: string;
  handoff_instructions?: string;
}

export interface AgentVersion {
  version: number;
  instructions: string;
  tone?: AgentTone;
  use_emojis?: boolean;
  rules?: string;
  handoff_instructions?: string;
  created_at: string;
  created_by: string | null; // null: la versión de fábrica
  is_current: boolean;
}

export interface SimulateMessage {
  role: "user" | "assistant";
  content: string;
}

export interface AgentSimulateOut {
  reply: string;
  handoff: boolean;
  handoff_note: string | null;
  sources_used: number;
}

export type DayKey = "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun";
// [["08:00", "12:00"], ["14:00", "18:00"]]
export type DayRanges = string[][];

export interface HoursIn {
  days: Partial<Record<DayKey, DayRanges>>;
  after_hours_message: string | null;
}

export interface Hours extends HoursIn {
  timezone: string;
  open_now: boolean;
  can_edit: boolean;
}

// --- Conocimiento (/knowledge) ---

export type KnowledgeStatus = "pending" | "processing" | "ready" | "failed";

export interface KnowledgeSource {
  id: string;
  title: string;
  source_type: string;
  status: KnowledgeStatus;
  error: string | null;
  chunk_count: number;
  characters: number;
  created_at: string;
  updated_at: string;
  created_by: string | null;
  can_edit: boolean;
}

export interface KnowledgeChunk {
  index: number;
  content: string;
  token_count: number | null;
  has_embedding: boolean;
}

export interface KnowledgeSourceDetail extends KnowledgeSource {
  chunks: KnowledgeChunk[];
}

export interface KnowledgeUpload extends KnowledgeSource {
  already_loaded: boolean; // el mismo texto ya estaba listo
}

// --- Consumo (/usage) ---

export type UsagePeriod = "this_month" | "last_month" | "last_7_days" | "last_30_days";

export interface UsageDay {
  day: string; // 2026-11-16, en la zona horaria del negocio
  conversations: number;
  inbound_messages: number;
  outbound_messages: number;
  ai_replies: number;
  input_tokens: number;
  output_tokens: number;
}

export type UsageTotals = Omit<UsageDay, "day">;

export interface UsageReport {
  period: UsagePeriod;
  start: string;
  end: string;
  timezone: string;
  // Primer día con datos: antes de esa fecha el consumo no se registraba.
  tracking_since: string | null;
  totals: UsageTotals;
  pricing: { configured: boolean; input_usd_per_million: number | null; output_usd_per_million: number | null };
  estimated_cost_usd: number | null;
  days: UsageDay[];
}
// Límites que también comprueba la API.
export const LIMITS = {
  password: 10,
  personName: 120,
  tenantName: 120,
  agentName: 80,
  instructions: 8000,
  instructionsMin: 20,
  rules: 4000,
  handoff: 4000,
  reply: 4096,
  afterHoursMessage: 500,
  knowledgeTitle: 200,
  knowledgeChars: 200_000,
  numbers: 5,
} as const;
