export type Dist = 'triangular' | 'uniform' | 'pert';
export type Status = 'implemented' | 'partial' | 'not_implemented';
export type Triple<T> = [T, T, T];
export type FactorKey = 'tef' | 'vuln' | 'primary' | 'secondary';

export interface Summary { mean: number; p50: number; p90: number; p95: number; max: number; n: number; appetite?: number; prob_exceed_appetite?: number }
export interface SimulateResponse {
  engine_version: string; distribution: Dist; n: number; seed: number;
  results: Record<string, Summary>;
  exceedance_current?: [number, number][];
  sensitivity_current?: Record<FactorKey, number>;
}

export type Role = 'admin' | 'analyst' | 'reviewer' | 'viewer';
export interface OrgRef { id: string; name: string; role: Role }
export interface Me {
  user: { id: string; email: string; name: string };
  org: OrgRef | null;
  orgs: OrgRef[];
  must_change_password: boolean;
}
export interface Member {
  user_id: string; email: string; name: string; role: Role; is_active: boolean; must_change_password: boolean; created_at: string;
}

export interface OrgSettings {
  appetite_annual: number; iterations: number; distribution: Dist; approval_valid_months: number;
  level_medium: number; level_high: number; level_critical: number; partial_coverage: number; include_drafts: boolean;
}
export interface Control {
  id: string; code: string; name: string; description: string; status: Status; tef_red: number; vuln_red: number; lm_red: number;
  coverage: number | null; cost: number | null; archived: boolean; used_in: number; updated_at: string;
}
export interface Effects { tef: number; vuln: number; lm: number }
export interface LinkOut {
  control_id: string; code: string; name: string; status: Status; archived: boolean; coverage: number | null; note: string;
  tef_red: number | null; vuln_red: number | null; lm_red: number | null; default: Effects; effective: Effects;
  origin?: Origin; evidence?: { id: string; title: string; url: string | null }[];
}
export interface EffectSuggestion {
  id: number; control_id: string; tef: number; vuln: number; lm: number; confidence: Confidence;
  sources: { source_type: string; reference: string; note: string; url: string; retrieved_at: string }[];
  gap: string; method: string; status: 'pending' | 'accepted' | 'rejected';
  created_at: string; decided_at: string | null; decided_by: string;
}
export interface ControlEffect extends LinkOut {
  suggestion: EffectSuggestion | null;
}
export type Origin = 'analyst' | 'ai_accepted' | 'ai_unreviewed';
export type Relevance = 'high' | 'medium' | 'low';
export interface RiskCandidate {
  id: number; name: string; description: string; asset: string; actor: string; relevance: Relevance;
  control_gap: string; regulator: string; overlap: string; fills: string[]; needs: string[];
  ranges: Record<FactorKey, Triple<number>>; status: 'new' | 'drafted' | 'dismissed';
  scenario_id: string | null; overlap_scenario_id: string | null; overlap_code: string; drafted_code: string;
  created_at: string; created_by: string;
}
export type CheckStatus = 'fix' | 'warn' | 'ok';
export interface HealthCheck {
  key: string; status: CheckStatus; title: string; detail: string;
  action: 'review' | 'controls' | 'library' | null;
}
export interface Health { scenario_id: string; version: number; checks: HealthCheck[]; ready: boolean }
export interface AgentTrace { type: string; tool: string; target: string; reason: string; ts: string }
export interface ImportRow {
  sheet: string; row_no: number | null; kind: string; status: 'ok' | 'check' | 'skipped' | 'created';
  message: string; payload: Record<string, unknown>;
}
export interface ImportPreview {
  settings: Record<string, number | string>;
  controls: { code: string; name: string; description: string; status: Status; tef_red: number; vuln_red: number; lm_red: number; coverage: number | null; cost: number | null }[];
  scenarios: { code: string; name: string; description: string; asset: string; ranges: Partial<Record<FactorKey, Triple<number>>>; source: string }[];
  rows: ImportRow[]; sheets: { name: string; rows: number }[]; tidy: string[];
  counts: { controls: number; scenarios: number; ready: number; checks: number };
}
export interface ImportReport {
  settings: number; controls_created: number; controls_skipped: number;
  scenarios_created: number; scenarios_skipped: number;
  items: { kind: string; name: string; status: 'created' | 'skipped'; message: string }[];
}
export interface ImportJob {
  id: number; filename: string; status: 'preview' | 'imported' | 'failed'; step: number;
  preview: ImportPreview; report: ImportReport | Record<string, never>;
  created_at: string; imported_at: string | null; created_by: string;
}
export interface ImportJobRow {
  id: number; filename: string; status: 'preview' | 'imported' | 'failed'; step: number;
  counts: { controls?: number; scenarios?: number; ready?: number; checks?: number };
  created_at: string; imported_at: string | null; created_by: string;
}
export type Confidence = 'high' | 'medium' | 'low';
export interface ScenarioSuggestion {
  id: number; scenario_id: string; version: number; factor: FactorKey;
  min: number; likely: number; max: number; confidence: Confidence;
  sources: { source_type: string; reference: string; note: string; url: string; retrieved_at: string }[];
  gap: string; method: string; status: 'pending' | 'accepted' | 'rejected';
  change_id: number | null; created_at: string; decided_at: string | null; decided_by: string;
}
export interface ScenarioDetail {
  id: string; project_id: string; code: string; name: string; description: string; status: string; archived: boolean; version: number; current_version: number;
  created_by: string; created_at: string; updated_at: string;
  tef: Triple<number>; vuln: Triple<number>; primary: Triple<number>; secondary: Triple<number>; controls: LinkOut[];
  origin?: Record<string, Origin>; confidence?: Record<string, Confidence | null>;
}
export interface ScenarioRow {
  id: string; code: string; name: string; status: string; version: number; archived: boolean; updated_at: string; created_by: string;
  last_run: { at: string; version: number; residual: number | null; inherent: number | null; stale: boolean } | null;
}
export interface SavePayload {
  project_id?: string; code?: string; name: string; description: string; tef: Triple<number>; vuln: Triple<number>; primary: Triple<number>; secondary: Triple<number>;
  controls: { control_id: string; tef_red: number | null; vuln_red: number | null; lm_red: number | null; note: string }[];
  version?: number;
}
export interface RunRow {
  run_id: string; version: number; n: number; seed: number; distribution: Dist; created_at: string; run_by: string;
  current: Summary | null; inherent: Summary | null;
}
export interface SavedRun extends SimulateResponse { run_id: string; created_at: string; scenario: { id: string; code: string; name: string; version: number } }
export interface RiskProject {
  id: string; name: string; year: number; risk_score: number; note: string;
  created_by: string; created_at: string; updated_at: string;
}
export interface DashScenario {
  id: string; code: string; name: string; status: string; version: number; inherent: number; residual: number; effectiveness: number;
  p90: number; p95: number; level: 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW';
  controls_level: string; controls_note: string;
}
export interface NextStep { kind: 'drafts' | 'ai_values' | 'controls'; count: number; text: string }
export interface Portfolio {
  count: number; residual: number; inherent: number; p90: number; p95: number; effectiveness: number; appetite: number;
  appetite_status: 'within' | 'exceeds'; appetite_remaining: number; prob_exceed_appetite: number; exceedance: [number, number][]; sum_of_p90: number;
}
export interface Dashboard {
  settings: OrgSettings; include_drafts: boolean; excluded: number; n: number; distribution: Dist; scenarios: DashScenario[]; portfolio: Portfolio | null;
  next_steps: NextStep[];
}
