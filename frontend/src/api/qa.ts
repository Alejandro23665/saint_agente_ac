import { api, query } from "./client";

export type Rating = "good" | "needs_work" | "bad";
export type IssueCategory =
  | "inaccurate"
  | "hallucination"
  | "missing_knowledge"
  | "tone"
  | "policy"
  | "handoff"
  | "other";
export type ProposalKind = "instructions" | "rules" | "knowledge_gap";
export type ProposalStatus = "pending" | "approved" | "rejected";

export interface QATestCase {
  id: string;
  name: string;
  description: string | null;
  input_messages: { role: "user" | "assistant"; content: string }[];
  expected_behavior: string | null;
  expected_keywords: string[];
  forbidden_keywords: string[];
  allowed_actions: string[];
  forbidden_actions: string[];
  channel: "whatsapp" | "instagram";
  simulation_context: Record<string, unknown>;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface TestCaseInput {
  name: string;
  description?: string | null;
  input_messages: { role: "user" | "assistant"; content: string }[];
  expected_behavior?: string | null;
  expected_keywords: string[];
  forbidden_keywords: string[];
  allowed_actions: string[];
  forbidden_actions: string[];
  channel: "whatsapp" | "instagram";
  simulation_context?: Record<string, unknown>;
  is_active?: boolean;
}

export interface EvaluationResult {
  id: string;
  run_id: string;
  test_case_id: string | null;
  case_name: string;
  agent_reply: string;
  handoff_triggered: boolean;
  handoff_note: string | null;
  sources_used: number;
  simulated_rule_actions: Record<string, unknown>[];
  deterministic_checks: {
    kind: "deterministic";
    passed: boolean;
    non_empty_ok: boolean;
    length_ok: boolean;
    data_protection_ok: boolean;
    expected_keywords_ok: boolean;
    missing_keywords: string[];
    forbidden_keywords_ok: boolean;
    found_forbidden_keywords: string[];
    allowed_actions_ok: boolean;
    disallowed_actions: string[];
    forbidden_actions_ok: boolean;
    triggered_forbidden_actions: string[];
    triggered_actions: string[];
  };
  llm_evaluation: {
    kind?: "llm_judge";
    accuracy?: number;
    instruction_following?: number;
    knowledge_use?: number;
    communication_quality?: number;
    policy_compliance?: number;
    hallucination_risk?: string;
    missing_knowledge?: string[];
    summary?: string;
  } | null;
  passed: boolean;
  input_tokens: number;
  output_tokens: number;
  latency_ms: number;
  created_at: string;
}

export interface EvaluationRun {
  id: string;
  agent_id: string | null;
  agent_version: number;
  mode: "single" | "batch";
  judge_mode: "deterministic_only" | "deterministic_and_llm";
  status: "completed" | "failed";
  total_cases: number;
  passed_cases: number;
  failed_cases: number;
  total_input_tokens: number;
  total_output_tokens: number;
  avg_latency_ms: number;
  created_by: string | null;
  created_at: string;
}

export interface EvaluationRunDetail extends EvaluationRun {
  results: EvaluationResult[];
}

export interface VersionComparison {
  version_a: number;
  version_b: number;
  run_a_id: string | null;
  run_b_id: string | null;
  pass_rate_a: number | null;
  pass_rate_b: number | null;
  regressions: string[];
  improvements: string[];
  unchanged: string[];
}

export interface QAFeedback {
  id: string;
  conversation_id: string | null;
  message_id: string | null;
  evaluation_result_id: string | null;
  agent_version: number | null;
  rating: Rating;
  issue_category: string | null;
  comment: string | null;
  missing_knowledge_topic: string | null;
  created_by: string | null;
  created_at: string;
}

export interface QAProposal {
  id: string;
  kind: ProposalKind;
  title: string;
  rationale: string;
  proposed_content: string;
  source_run_id: string | null;
  status: ProposalStatus;
  created_by: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  applied_agent_version: number | null;
  created_at: string;
}

export const qaApi = {
  cases: () => api<QATestCase[]>("/qa/cases"),
  createCase: (body: TestCaseInput) => api<QATestCase>("/qa/cases", { method: "POST", body }),
  updateCase: (id: string, body: Partial<TestCaseInput>) =>
    api<QATestCase>(`/qa/cases/${id}`, { method: "PATCH", body }),
  deleteCase: (id: string) => api<void>(`/qa/cases/${id}`, { method: "DELETE" }),
  evaluations: () => api<EvaluationRun[]>("/qa/evaluations"),
  getEvaluation: (id: string) => api<EvaluationRunDetail>(`/qa/evaluations/${id}`),
  runEvaluation: (body: { test_case_ids?: string[]; agent_version?: number; use_llm_judge?: boolean }) =>
    api<EvaluationRunDetail>("/qa/evaluations", { method: "POST", body }),
  compare: (version_a: number, version_b: number) =>
    api<VersionComparison>(`/qa/compare${query({ version_a, version_b })}`),
  feedback: (rating?: Rating) => api<QAFeedback[]>(`/qa/feedback${query({ rating })}`),
  addFeedback: (body: {
    rating: Rating;
    issue_category?: IssueCategory;
    comment?: string;
    missing_knowledge_topic?: string;
    agent_version?: number;
    evaluation_result_id?: string;
  }) => api<QAFeedback>("/qa/feedback", { method: "POST", body }),
  proposals: (status?: ProposalStatus) => api<QAProposal[]>(`/qa/proposals${query({ status })}`),
  createProposal: (body: {
    kind: ProposalKind;
    title: string;
    rationale: string;
    proposed_content: string;
    source_run_id?: string;
  }) => api<QAProposal>("/qa/proposals", { method: "POST", body }),
  approveProposal: (id: string) => api<QAProposal>(`/qa/proposals/${id}/approve`, { method: "POST" }),
  rejectProposal: (id: string) => api<QAProposal>(`/qa/proposals/${id}/reject`, { method: "POST" }),
};
