export type NodeStatus = "pending" | "running" | "done" | "skipped" | "failed";

export interface GraphNode {
  id: string;
  kind: string;
  params: Record<string, unknown>;
  depends_on: string[];
  reason: string;
  status: NodeStatus;
  output: Record<string, unknown> | null;
  error: string | null;
  started_ms: number | null;
  ended_ms: number | null;
  inserted_at_runtime: boolean;
}

export interface Citation { source_id: string; title?: string | null; data_status: string; score?: number | null }

export interface ModelCall {
  node_id: string; role: string; tier: number; provider: string; model_id: string;
  input_tokens: number; output_tokens: number; cost_usd: number; latency_ms: number;
  latency_simulated: boolean; ok: boolean; error: string | null;
}

export interface ToolCall { node_id: string; tool: string; ok: boolean; error: string | null; detail: Record<string, unknown> }

export interface QueryResponse {
  request_id: string;
  created_at: string;
  query: string;
  mode: "adaptive" | "fixed";
  provider_mode: string;
  status: string;
  answer: string | null;
  confidence: number | null;
  complexity: number | null;
  citations: Citation[];
  graph: { nodes: Record<string, GraphNode>; skipped?: Record<string, string> };
  usage: { input_tokens: number; output_tokens: number; cost_usd: number; latency_ms: number; model_calls: number; tool_calls: number; escalations: number };
  notes: string[];
  simulated: boolean;
  routing: {
    selected_role?: string; selected_model?: string; final_role?: string; reasons?: string[];
    estimated_cost_usd?: number; fixed_estimate_usd?: number; severity?: string; drivers?: string[];
    classification?: { primary_task: string; data_need: string; is_enterprise: boolean; risk_flags: string[]; evidence: Record<string, string[]> };
    decisions?: { node_id: string; confidence: number; action: string; reason: string }[];
    executed_path?: string[]; planning_ms?: number;
    desk?: { desk: string; persona: string; name: string; role: string };
  };
  confidence_detail: { score: number; raw_score: number; signals: Record<string, number>; weights_used: Record<string, number>; calibrated: boolean } | null;
  model_calls: ModelCall[];
  tool_calls: ToolCall[];
  budget: { max_usd: number; spent_usd: number; max_tokens: number; spent_tokens: number; max_ms: number; elapsed_ms: number; exhausted_reason: string | null } | null;
}

export interface TraceRow {
  request_id: string; created_at: string; query: string; mode: string; provider_mode: string; status: string;
  confidence: number | null; complexity: number | null; cost_usd: number; latency_ms: number; escalations: number;
}

export interface Metrics {
  overview: {
    total_requests: number; successful_requests: number; success_rate: number; avg_latency_ms: number;
    p50_latency_ms: number; p95_latency_ms: number; avg_cost_usd: number; total_cost_usd: number; total_tokens: number;
    input_tokens: number; output_tokens: number; escalation_rate: number; avg_confidence: number; simulated_requests: number;
  };
  cost: {
    by_model: Record<string, { calls: number; cost_usd: number; input_tokens: number; output_tokens: number; avg_latency_ms: number; failures: number }>;
    fixed_pipeline_estimate_usd: number; savings_vs_fixed_usd: number; savings_vs_fixed_pct: number; note: string;
  };
  routing: {
    selected_role: Record<string, number>; final_role: Record<string, number>; top_paths: [string, number][];
    tool_usage: Record<string, number>; status: Record<string, number>;
  };
  rag: {
    retrieval_requests: number; retrieval_rate: number; avg_relevance: number; top_documents: [string, number][];
    citation_data_status: Record<string, number>;
  };
  series: { t: string; latency_ms: number; cost_usd: number; confidence: number | null; complexity: number | null; role: string | null; escalated: boolean }[];
}

export interface BenchSummary {
  n: number; accuracy: number; task_success_rate: number; avg_cost_usd: number; p50_latency_ms: number; p95_latency_ms: number;
  avg_input_tokens: number; avg_output_tokens: number; avg_model_calls: number; escalation_rate: number;
  unnecessary_escalation_rate: number; routing_accuracy: number | null; under_provisioned_rate: number | null;
  over_provisioned_rate: number | null; ece: number; brier: number | null; retrieval_rate: number;
  rag_retrieval_accuracy: number | null;
  by_tier: Record<string, { n: number; accuracy: number; task_success_rate: number; avg_cost_usd: number; avg_latency_ms: number; escalation_rate: number }>;
  by_type: Record<string, { n: number; accuracy: number; task_success_rate: number; avg_cost_usd: number }>;
  final_role_mix: Record<string, number>;
  reliability: { bin: number; confidence: number; accuracy: number; n: number }[];
}

export interface Benchmark {
  meta: { run_id: string; provider_mode: string; simulated: boolean; split: string; n_items: number; seconds: number; total_cost_usd: number };
  summary: Record<string, BenchSummary>;
  comparison: { cost_change_pct: number; p50_latency_change_pct: number; p95_latency_change_pct: number; accuracy_change_pts: number; task_success_change_pts: number; tokens_change_pct: number };
  paired_bootstrap: Record<string, [number, number, number]>;
}

export interface AppConfig {
  provider_mode: string; fallback_reasons: string[]; api_key_present: boolean;
  models: Record<string, { role: string; tier: number; display_name: string; model_id: string | null; configured: boolean; price_in_per_m: number; price_out_per_m: number; family: string; optional: boolean }>;
  budget_defaults: { max_usd: number; max_tokens: number; max_ms: number };
  confidence_thresholds: { high: number; low: number; source: string };
  routing_policy: string; calibrated: boolean; max_escalations: number;
}

// ---- department desks
export type DeskId = "hr" | "support";
export interface Persona {
  id: string; employee_id: string; role: string; label: string; blurb: string; name: string;
  job_title: string | null; can_read: string[]; can_upload: boolean;
}
export interface DeskInfo { name: string; department: string; blurb: string; documents: number; chunks: number; personas: Persona[]; as_of: string | null; data_status: string }
export interface Workflow { label: string; query: string }
export interface DeskMe {
  employee_id: string; name: string; role: string; role_label: string; desk: DeskId; dept_id: string;
  scope: { tables: Record<string, { rows: number; columns: string[] }>; documents: string[]; reports: string[] };
  workflows: Workflow[];
}
export interface DeskDoc {
  document_id: string; title: string; department: string; access: string; access_label: string; version: string;
  effective_date: string | null; owner: string | null; document_type: string | null; data_status: string; source: string;
  filename: string | null; chunks: number; sections: string[]; readable: boolean; uploaded_by: string | null;
}
export interface DeskDocChunks extends Omit<DeskDoc, "chunks"> { chunks: { chunk_id: string; section: string; text: string }[] }
