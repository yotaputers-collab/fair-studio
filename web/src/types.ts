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
}
export interface ScenarioDetail {
  id: string; code: string; name: string; description: string; status: string; archived: boolean; version: number; current_version: number;
  created_by: string; created_at: string; updated_at: string;
  tef: Triple<number>; vuln: Triple<number>; primary: Triple<number>; secondary: Triple<number>; controls: LinkOut[];
}
export interface ScenarioRow {
  id: string; code: string; name: string; status: string; version: number; archived: boolean; updated_at: string; created_by: string;
  last_run: { at: string; version: number; residual: number | null; inherent: number | null; stale: boolean } | null;
}
export interface SavePayload {
  code?: string; name: string; description: string; tef: Triple<number>; vuln: Triple<number>; primary: Triple<number>; secondary: Triple<number>;
  controls: { control_id: string; tef_red: number | null; vuln_red: number | null; lm_red: number | null; note: string }[];
  version?: number;
}
export interface RunRow {
  run_id: string; version: number; n: number; seed: number; distribution: Dist; created_at: string; run_by: string;
  current: Summary | null; inherent: Summary | null;
}
export interface SavedRun extends SimulateResponse { run_id: string; created_at: string; scenario: { id: string; code: string; name: string; version: number } }
export interface DashScenario {
  id: string; code: string; name: string; status: string; version: number; inherent: number; residual: number; effectiveness: number;
  p90: number; p95: number; level: 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW';
}
export interface Portfolio {
  count: number; residual: number; inherent: number; p90: number; p95: number; effectiveness: number; appetite: number;
  appetite_status: 'within' | 'exceeds'; appetite_remaining: number; prob_exceed_appetite: number; exceedance: [number, number][]; sum_of_p90: number;
}
export interface Dashboard {
  settings: OrgSettings; include_drafts: boolean; excluded: number; n: number; distribution: Dist; scenarios: DashScenario[]; portfolio: Portfolio | null;
}
