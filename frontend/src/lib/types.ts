export type TrustLabel = 'verified' | 'warning' | 'cannot_answer'

export interface Dataset {
  dataset_id: string
  name: string
  description: string
  format: string
  file_size_bytes: number
  rows: number
  columns: number
  status: string
  profile_status: string
  quality_status: string
  quality_score: number | null
  current_version: number
  is_sample: boolean
  created_at: string
  updated_at: string
}

export interface DatasetVersion {
  version_id: string
  dataset_id: string
  version_number: number
  label: string
  note: string
  rows: number
  columns: number
  source_filename: string
  file_size_bytes: number
  created_at: string
}

export interface NumericProfile {
  count: number
  mean: number
  median: number
  std: number
  min: number
  max: number
  sum: number
  q1: number
  q3: number
  iqr: number
  lower_fence: number
  upper_fence: number
  skew: number
  kurtosis: number
  outliers_iqr: number
  outliers_mad: number
  zeros: number
  negative: number
}

export interface ColumnProfile {
  name: string
  dtype: string
  semantic_type: string
  missing_count: number
  missing_pct: number
  unique_count: number
  unique_pct: number
  top_values: { value: string; count: number; pct: number }[]
  numeric: NumericProfile | null
  datetime: { min: string; max: string; count: number } | null
  histogram: { bins: number[]; counts: number[] }
  sample_values: string[]
  anomalies: string[]
  type_inconsistent: number
  role_hint: string
}

export interface QualityIssue {
  issue_id: string
  category: string
  severity: 'high' | 'medium' | 'low' | string
  column: string | null
  affected_rows: number
  affected_pct: number
  explanation: string
  suggested_action: string
  operation: Record<string, any>
  preview: any[]
}

export interface QualityBlock {
  completeness: number
  uniqueness: number
  validity: number
  consistency: number
  type_conformity: number
  overall: number
  band: string
  missing_pct: number
  duplicate_pct: number
  outlier_pct: number
  constant_columns: number
  issue_counts: { high: number; medium: number; low: number }
}

export interface DatasetProfile {
  dataset_id: string
  version_id: string
  profile_id: string
  rows: number
  columns: number
  missing_cells: number
  duplicate_rows: number
  memory_bytes: number
  column_profiles: ColumnProfile[]
  correlations: { columns: string[]; values: (number | null)[][] } | null
  correlation_pairs: { x: string; y: string; pearson: number | null; spearman: number | null; abs_r: number }[]
  numeric_columns: string[]
  categorical_columns: string[]
  datetime_columns: string[]
  quality: QualityBlock
  issues: QualityIssue[]
  suggestions: string[]
  created_at: string
}

export interface PreviewColumn {
  name: string
  dtype: string
  semantic_type: string
  nullable: boolean
}

export interface PreviewResponse {
  dataset_id: string
  version_number: number
  columns: PreviewColumn[]
  rows: Record<string, any>[]
  total_rows: number
  total_rows_unfiltered: number
  page: number
  page_size: number
  pages: number
  sort_by: string | null
  order: string
  search: string
}

export interface SampleDataset {
  key: string
  name: string
  description: string
  is_synthetic: boolean
}

export interface PlanStep {
  step_id: string
  operation: string
  columns: string[]
  parameters: Record<string, any>
  description: string
}

export interface AnalysisPlan {
  plan_id: string
  analysis_id: string
  version: number
  status: string
  intent: string
  target: string | string[] | null
  group_by: string | null
  aggregation: string | null
  top_n: number | null
  limit: number | null
  sort: string | null
  method: string | null
  alpha: number | null
  group_values: string[] | null
  features: string[] | null
  n_clusters: number | null
  horizon: number | null
  frequency: string | null
  summary: string | null
  steps: PlanStep[]
  operations: PlanStep[]
  assumptions: string[]
  limitations: string[]
  verification_methods: string[]
  validation: { valid: boolean; errors: string[]; warnings: string[]; checked_against?: string }
  clarification_question?: string | null
  knowledge_refs?: KnowledgeRef[]
  model?: { intent_model?: string; model_intent?: string; model_confidence?: number | null; intent_override?: boolean }
  engine?: string
  plan: Record<string, any>
  approved_at?: string | null
  rejected_at?: string | null
  created_at?: string
  updated_at?: string
}

export interface KnowledgeRef {
  chunk_id?: string
  document_id?: string
  title: string
  heading: string
  content: string
  source?: string
  score?: number
}

export interface Analysis {
  analysis_id: string
  session_id?: string | null
  dataset_id: string
  version_id?: string | null
  question: string
  original_question?: string
  status: string
  current_stage: string
  intent?: string | null
  trust_label?: TrustLabel | string | null
  requires_user_action: boolean
  clarification_question?: string | null
  error?: string | null
  plan?: AnalysisPlan
  result?: AnalysisResult | null
  created_at?: string
  updated_at?: string
}

export interface ChartSpec {
  id: string
  type: 'bar' | 'histogram' | 'scatter' | 'scatter_groups' | 'line' | 'heatmap' | string
  title: string
  x_label: string
  y_label: string
  data: Record<string, any>
  description?: string
}

export interface TableSpec {
  id: string
  title: string
  columns: string[]
  rows: Record<string, any>[]
}

export interface WorkerResult {
  intent: string
  summary: string
  headline: string
  headline_label: string
  metrics: Record<string, any>
  tables: TableSpec[]
  charts: ChartSpec[]
  primary_values: Record<string, any>
  details: Record<string, any>
  warnings: string[]
  claims: { text: string; key: string; value: any }[]
}

export interface EvidencePayload {
  evidence_id: string
  method: string
  input_refs: Record<string, any>
  expected: any
  observed: any
  tolerance: any
  details: Record<string, any>
}

export interface VerificationCheck {
  check_id: string
  category: string
  name: string
  status: 'passed' | 'failed' | 'warning' | 'not_applicable' | string
  description: string
  expected: any
  observed: any
  reason: string
  evidence_id: string
  evidence: EvidencePayload
}

export interface VerificationReport {
  verification_id: string
  analysis_id: string
  execution_id?: string
  trust_label: TrustLabel | string
  summary: {
    total_checks: number
    passed: number
    failed: number
    warnings?: number
    not_applicable: number
  }
  checks: VerificationCheck[]
  limitations: string[]
  explanation: string
  policy_version: string
  created_at?: string
  engine?: string
}

export interface Artifact {
  artifact_id: string
  kind: string
  name: string
  content: string
}

export interface AnalysisResult {
  analysis_id: string
  status: string
  trust_label: TrustLabel | string
  question: string
  intent: string
  headline: string
  headline_label: string
  summary: string
  result: WorkerResult
  explanation: {
    summary: string
    headline: string
    headline_label: string
    method: string
    assumptions: string[]
    limitations: string[]
    trust_explanation: string
    how_to_read: string[]
    claims: { text: string; key: string; value: any }[]
  }
  verification: VerificationReport | null
  execution: {
    execution_id: string
    status: string
    duration_ms: number
    started_at: string
    finished_at: string
    plan_id: string
    plan_version: number
  }
  artifacts: Artifact[]
}

export interface ChatSession {
  session_id: string
  title: string
  dataset_id: string | null
  status: string
  analysis_count?: number
  created_at: string
  last_activity_at: string
  analyses?: Analysis[]
}

export interface ChatMessage {
  message_id: string
  session_id: string
  role: 'user' | 'assistant' | string
  content: string
  analysis_id: string | null
  trust_label?: string | null
  created_at: string
  analysis?: Analysis
}

export interface SystemStatus {
  status: string
  version: string
  trust_policy_version: string
  database: { status: string; engine: string }
  model: {
    provider: string
    name: string
    version: string
    status: string
    mode: string
    external_api: boolean
    algorithm: string
    training_examples: number
    training_accuracy: number | null
    loaded_from_disk: boolean
    intents: string[]
    optional_ollama: Record<string, any>
  }
  sandbox: {
    mode: string
    containerized: boolean
    docker_available: boolean
    timeout_seconds: number
    memory_limit_mb: number
    network_disabled_in_worker: boolean
    note: string
  }
  knowledge: { status: string; chunks?: number; documents?: number; faiss?: boolean; retrieval?: string }
  frontend: { built: boolean; served_by: string }
  limits: { max_upload_mb: number }
  engines: { id: number; name: string; module: string; status: string }[]
  counts: Record<string, number>
  time: string
  external_llm_api_used: boolean
}

export interface TrafficLatest {
  timestamp: string
  speed_kmh: number
  volume_vph: number
  congestion: 'free_flow' | 'moderate' | 'severe' | string
  quality_flag: string
}

export interface TrafficSensor {
  sensor_id: string
  road_name: string
  region: string
  latitude: number
  longitude: number
  status: string
  is_sample: boolean
  description: string
  latest: TrafficLatest | null
  average_speed_kmh: number | null
  average_volume_vph: number | null
  observation_count: number
  coverage_pct: number
  suspect_pct: number
  data_quality: string
  forecast_available: boolean
  first_observation: string | null
  last_observation: string | null
}

export interface TrafficSummary {
  is_sample: boolean
  notice: string
  active_sensors: number
  total_sensors: number
  average_recorded_speed_kmh: number | null
  average_traffic_volume_vph: number | null
  congestion_observations: number
  congestion_share_pct: number
  observation_count: number
  period_start: string | null
  period_end: string | null
  step_minutes: number
  note: string
}

export interface TrafficHistory {
  sensor_id: string
  road_name: string
  region: string
  latitude: number
  longitude: number
  interval: string
  is_sample: boolean
  items: { timestamp: string; speed_kmh: number; volume_vph: number; quality_flag: string; aggregated?: boolean }[]
  summary: Record<string, any>
  quality_note: string
}

export interface TrafficForecast {
  forecast_id: string
  sensor_id: string
  road_name: string
  region: string
  horizon_minutes: number
  status: string
  is_sample: boolean
  predicted_speed_kmh: number
  predicted_speed_band: string
  baseline_speed_kmh: number
  model: string
  baseline: string
  generated_at: string
  generation_time_ms: number
  training_period: { start: string; end: string }
  test_period: { start: string; end: string; slots: number }
  metrics: { mae: number; rmse: number; mape_pct: number | null; baseline_mae: number; baseline_rmse: number; baseline_mape_pct: number | null; mae_improvement_pct: number }
  data_quality: Record<string, any>
  leakage_checks: string[]
  prediction_interval: { level: number; lower: number; upper: number }
  future: { timestamp: string; horizon_minutes: number; predicted_speed_kmh: number; lower_95: number; upper_95: number; baseline_speed_kmh: number; band: string }[]
  chart: {
    history: { timestamp: string; speed_kmh: number }[]
    holdout_actual: { timestamp: string; speed_kmh: number }[]
    holdout_predicted: { timestamp: string; speed_kmh: number }[]
    holdout_baseline: { timestamp: string; speed_kmh: number }[]
    forecast: { timestamp: string; speed_kmh: number; lower: number; upper: number }[]
    baseline_future: { timestamp: string; speed_kmh: number }[]
    forecast_start: string
    note: string
  }
}

export interface BenchmarkSystemSummary {
  total_cases: number
  correct: number
  accuracy: number
  accuracy_ci95: { low: number; high: number } | null
  verified_count: number
  incorrect_verified: number
  false_verified_rate: number | null
  false_verified_ci95: { low: number; high: number } | null
  correct_verifiable: number
  correct_not_verified: number
  false_rejection_rate: number | null
  warning_count: number
  cannot_answer_count: number
  failed_runs: number
  average_latency_ms: number
  median_latency_ms: number
  cost_per_analysis_usd: number
  total_cost_usd: number
  label: string
}

export interface BenchmarkResultRow {
  result_id: string
  benchmark_id: string
  case_id: string
  category: string
  question: string
  dataset_name: string
  system: string
  expected: string
  actual: string
  correct: boolean
  trust_label: string | null
  status: string
  duration_ms: number
  details: Record<string, any>
}

export interface BenchmarkSummary {
  by_system: Record<string, BenchmarkSystemSummary>
  systems: { id: string; label: string }[]
  categories: { id: string; label: string }[]
  per_category: Record<string, any>[]
  ablation: { name: string; system: string; accuracy: number; false_verified_rate: number | null; false_rejection_rate: number | null; verified: number }[]
  ablation_note: string
  failures: Record<string, any>[]
  key_finding: string
  confidence_interval_method: string
  metric_definitions: Record<string, string>
}

export interface BenchmarkRun {
  benchmark_id: string
  benchmark_name: string
  status: string
  config: { categories?: string[]; systems?: string[]; case_ids?: string[] }
  summary: BenchmarkSummary | Record<string, never>
  error?: string | null
  created_at: string
  finished_at?: string | null
  case_count?: number
  results?: BenchmarkResultRow[]
}
