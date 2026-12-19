export type ModuleStatus =
  | 'completed'
  | 'not_requested'
  | 'not_checked'
  | 'unavailable'
  | 'failed'
  | 'partial';

export type RiskCategory = 'LOW' | 'MEDIUM' | 'HIGH';
export type InputType = 'url' | 'message' | 'screenshot' | 'combined';
export type ReputationState = 'malicious' | 'no_result' | 'unavailable' | 'not_requested';

export interface EvidenceItem {
  source_module: string;
  finding_code: string;
  summary: string;
  severity?: 'info' | 'low' | 'medium' | 'high' | null;
  attribution?: Record<string, unknown> | null;
  origin: string;
}

export interface RecommendationItem {
  code: string;
  priority: 'low' | 'medium' | 'high';
  text: string;
  trigger_evidence: string[];
}

export interface RiskSummary {
  category: RiskCategory;
  score: number | null;
  rationale: string;
  is_partial: boolean;
}

export interface ReputationResult {
  provider: string | null;
  domain_queried: string | null;
  status: ReputationState;
  detail: string;
  checked_at: string | null;
  cached?: boolean;
}

export interface ShapFeatureItem {
  feature: string;
  label: string;
  value: number;
  shap_value: number;
  direction: 'increases_risk' | 'decreases_risk' | 'neutral';
  explanation: string;
}

export interface UrlAnalysisDetail {
  normalized_url: string;
  origin: string;
  parsed: Record<string, unknown>;
  phishing_probability: number | null;
  model_verdict: 'phishing_likely' | 'legitimate_likely' | null;
  risk_category: RiskCategory | null;
  shap_base_value: number | null;
  shap_features: ShapFeatureItem[];
  reputation: ReputationResult;
  module_status: ModuleStatus;
  error_message: string | null;
}

export interface TokenAttributionItem {
  token: string;
  score: number;
  direction: 'increases_risk' | 'decreases_risk' | 'neutral';
}

export interface TacticIndicatorItem {
  tactic: string;
  label: string;
  detected: boolean;
  source: 'indicator_rules_only';
  matched_phrases: string[];
  explanation: string;
}

export interface MessageAnalysisDetail {
  origin: string;
  char_count: number;
  suspicious_probability: number | null;
  model_verdict: 'suspicious' | 'legitimate' | null;
  risk_category: RiskCategory | null;
  token_attribution_status: string;
  token_attribution_note: string;
  token_attributions: TokenAttributionItem[];
  tactic_indicators: TacticIndicatorItem[];
  tactic_source_note: string;
  embedded_urls: string[];
  module_status: ModuleStatus;
  error_message: string | null;
}

export interface OcrLine {
  text: string;
  confidence: number;
}

export interface OcrDetail {
  status: ModuleStatus;
  engine: string;
  extracted_text: string;
  avg_confidence: number | null;
  line_count: number;
  lines: OcrLine[];
  image_width: number | null;
  image_height: number | null;
  image_deleted: boolean;
  caveat: string;
  error_message: string | null;
}

export interface AnalysisResponse {
  request_id: string;
  status: 'completed' | 'partial';
  generated_at: string;
  input_type: InputType;
  safe_summary: string;
  model_versions: Record<string, string | null>;
  module_statuses: Record<string, ModuleStatus>;
  risk: RiskSummary;
  evidence: EvidenceItem[];
  recommendations: RecommendationItem[];
  url_results: UrlAnalysisDetail[];
  message_result: MessageAnalysisDetail | null;
  ocr_result: OcrDetail | null;
  reputation_results: ReputationResult[];
  history_saved: boolean;
  disclaimer: string;
}

export interface ApiErrorPayload {
  request_id?: string;
  status?: 'error';
  error?: {
    code: string;
    message: string;
    field?: string | null;
    retryable?: boolean;
  };
}

export interface SessionRecord {
  id: string;
  request_id: string;
  input_type: InputType;
  safe_summary: string;
  teaser: string;
  generated_at: string;
  risk_category: RiskCategory;
  status: 'completed' | 'partial';
  saved_in_db: boolean;
  response?: AnalysisResponse;
  evidence_preview?: Array<{
    source_module: string;
    finding_code: string;
    safe_summary: string;
    attribution_ref?: string;
  }>;
}

export interface SimulatorScenario {
  id: string;
  title: string;
  channel: string;
  difficulty: string;
  prompt: string;
}

export interface SimulatorOption {
  id: string;
  label: string;
}

export interface SimulatorGrade {
  scenario_id: string;
  correct: boolean;
  action_correct: boolean;
  score: number;
  signal_match_pct: number;
  expected_signals: string[];
  expected_action: string;
  missed_signals: string[];
  extra_signals: string[];
  explanation: string;
}

export interface SimulatorProgress {
  session_key: string;
  total_attempts: number;
  correct_attempts: number;
  unique_scenarios_completed: number;
  total_score: number;
  scenario_scores: Record<string, number>;
}

export interface HealthResponse {
  request_id: string;
  status: string;
  generated_at: string;
  service: string;
  policy_version: string;
  modules: {
    url_model: { status: string; model_id: string; schema_version: string; schema_checksum: string };
    message_model: { status: string; model_id: string; epochs_trained?: number | null };
    ocr: { status: string; engine: string; loaded: boolean };
    reputation: { status: string; provider: string | null };
    database: { status: string; history_records_saved: number; raw_inputs_retained: boolean };
  };
}

export interface DriftFeatureReport {
  modality: 'url' | 'message';
  feature: string;
  sample_count: number;
  reference_mean: number | null;
  current_mean: number | null;
  psi: number | null;
  status: string;
}

export interface MonitoringSummaryResponse {
  request_id: string;
  status: string;
  generated_at: string;
  drift: {
    status: string;
    reference_date: string | null;
    current_date: string;
    url_sample_count: number;
    message_sample_count: number;
    labels_available: boolean;
    performance_degradation_measured: number | null;
    performance_note: string;
    automatic_retraining: boolean;
    review_alert: boolean;
    includes_simulated_shift: boolean;
    psi_thresholds: Record<string, number>;
    feature_groups: DriftFeatureReport[];
  };
  models: Array<{
    model_id: string;
    task: string;
    version: string;
    artifact_checksum: string | null;
    feature_schema: string | null;
    created_at: string;
    active: number;
  }>;
  policy: {
    policy_version: string;
    url_thresholds?: Record<string, unknown>;
    message_thresholds?: Record<string, unknown>;
    selection_method?: string;
  };
  services: Record<string, string>;
}

export interface ModelsMetricsResponse {
  dataset_audit: Record<string, unknown> | null;
  url_catboost: Record<string, unknown> | null;
  url_xgboost: Record<string, unknown> | null;
  message_distilbert: Record<string, unknown> | null;
  message_tfidf: Record<string, unknown> | null;
  risk_policy: Record<string, unknown> | null;
  plots: Record<string, boolean>;
}
