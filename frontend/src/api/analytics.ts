import { api, query } from "./client";

export type DataStatus = "complete" | "partial" | "unavailable";
export type ChannelFilter = "whatsapp" | "instagram" | "manual" | "agent" | "rule";

export interface CurrencyAmount {
  currency: string;
  amount: number;
  is_estimated: boolean;
}

export interface MetricDefinition {
  key: string;
  label: string;
  source: string;
  period_basis: string;
  status: DataStatus;
  note: string;
}

export interface FilterOption {
  id: string;
  label: string;
}

export interface AnalyticsFiltersMeta {
  pipelines: FilterOption[];
  owners: FilterOption[];
  agents: FilterOption[];
  channels: FilterOption[];
}

export interface OpportunitiesMetrics {
  created_in_period: number;
  open_in_period: number;
  open_total_current: number;
  won_in_period: number;
  lost_in_period: number;
  win_rate_pct: number | null;
  estimated_open_value_by_currency: CurrencyAmount[];
  estimated_won_value_by_currency: CurrencyAmount[];
  opportunities_without_value: number;
  disclaimer: string;
  data_status: DataStatus;
}

export interface StageFunnelMetric {
  stage_id: string;
  stage_name: string;
  color: string;
  position: number;
  current_open_count: number;
  entered_count: number;
  conversion_from_previous_pct: number | null;
  avg_hours_in_stage: number | null;
  duration_samples: number;
}

export interface FunnelMetrics {
  pipeline_id: string | null;
  pipeline_name: string | null;
  stages: StageFunnelMetric[];
  data_status: DataStatus;
  note: string;
}

export interface ResponseTimeMetrics {
  conversations_with_inbound: number;
  conversations_replied: number;
  conversations_unreplied: number;
  avg_first_response_seconds: number | null;
  median_first_response_seconds: number | null;
  avg_bot_response_seconds: number | null;
  avg_human_response_seconds: number | null;
  data_status: DataStatus;
  note: string;
}

export interface FollowupsMetrics {
  total_in_period: number;
  pending_review: number;
  scheduled: number;
  sent: number;
  cancelled: number;
  failed: number;
  by_trigger: Record<string, number>;
  by_channel: Record<string, number>;
  data_status: DataStatus;
  note: string;
}

export interface AppointmentsMetrics {
  total_in_period: number;
  requested: number;
  confirmed: number;
  completed: number;
  cancelled: number;
  no_show: number;
  by_source: Record<string, number>;
  completion_rate_pct: number | null;
  data_status: DataStatus;
  note: string;
}

export interface QuotesOrdersMetrics {
  quotes_created: number;
  quotes_draft: number;
  quotes_sent: number;
  quotes_accepted: number;
  quotes_rejected: number;
  quotes_expired: number;
  quotes_cancelled: number;
  acceptance_rate_pct: number | null;
  quoted_amount_by_currency: CurrencyAmount[];
  accepted_amount_by_currency: CurrencyAmount[];
  orders_created: number;
  orders_by_status: Record<string, number>;
  orders_payment_confirmed_count: number;
  disclaimer: string;
  data_status: DataStatus;
}

export interface CampaignsMetrics {
  campaigns_in_period: number;
  by_status: Record<string, number>;
  recipients_total: number;
  pending: number;
  accepted: number;
  delivered: number;
  read: number;
  replied: number;
  failed: number;
  skipped: number;
  cancelled: number;
  delivery_rate_pct: number | null;
  read_rate_pct: number | null;
  attribution_available: boolean;
  attribution_note: string;
  data_status: DataStatus;
  note: string;
}

export interface ChannelPerformance {
  channel: string;
  conversations: number;
  avg_first_response_seconds: number | null;
  opportunities_created: number;
  opportunities_won: number;
  followups_sent: number;
}

export interface OwnerPerformance {
  user_id: string;
  name: string;
  opportunities_open: number;
  opportunities_won: number;
  opportunities_lost: number;
  estimated_won_by_currency: CurrencyAmount[];
  conversations_assigned: number;
}

export interface AgentPerformance {
  agent_id: string;
  name: string;
  conversations: number;
  handoffs_to_human: number;
  avg_first_response_seconds: number | null;
}

export interface DailyMetricPoint {
  day: string;
  conversations: number;
  opportunities_created: number;
  opportunities_won: number;
  appointments: number;
  quotes_created: number;
}

export interface AuditCountItem {
  label: string;
  count: number;
}

export interface AuditRecommendation {
  title: string;
  detail: string;
  target_path: string;
  action_label: string;
}

export interface WeeklyAuditSummary {
  top_intents: AuditCountItem[];
  top_loss_reasons: AuditCountItem[];
  unanswered_questions: string[];
  negative_sentiment_count: number;
  handoff_requested_count: number;
  recommendations: AuditRecommendation[];
}

export interface CommercialAnalyticsReport {
  timezone: string;
  generated_at: string;
  filters: {
    date_from: string;
    date_to: string;
    pipeline_id: string | null;
    channel: ChannelFilter | null;
    owner_user_id: string | null;
    agent_id: string | null;
  };
  filters_meta: AnalyticsFiltersMeta;
  opportunities: OpportunitiesMetrics;
  funnel: FunnelMetrics;
  response_time: ResponseTimeMetrics;
  followups: FollowupsMetrics;
  appointments: AppointmentsMetrics;
  quotes_and_orders: QuotesOrdersMetrics;
  campaigns: CampaignsMetrics;
  breakdowns: {
    by_channel: ChannelPerformance[];
    by_owner: OwnerPerformance[];
    by_agent: AgentPerformance[];
    daily_series: DailyMetricPoint[];
  };
  weekly_audit?: WeeklyAuditSummary;
  definitions: MetricDefinition[];
}

export interface AnalyticsQueryParams {
  date_from?: string;
  date_to?: string;
  pipeline_id?: string;
  channel?: ChannelFilter | "";
  owner_user_id?: string;
  agent_id?: string;
}

export const analyticsApi = {
  commercial: (params: AnalyticsQueryParams = {}) =>
    api<CommercialAnalyticsReport>(`/analytics/commercial${query({ ...params })}`),
};
