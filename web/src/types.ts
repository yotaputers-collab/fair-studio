export type Dist = 'triangular' | 'uniform' | 'pert';
export type Status = 'implemented' | 'partial' | 'not_implemented';
export type Triple<T> = [T, T, T];
export type FactorKey = 'tef' | 'vuln' | 'primary' | 'secondary';

/** Form state: everything is text while the person types. */
export interface ControlDraft { key: string; id: string; name: string; tef: string; vuln: string; lm: string; status: Status }
export interface ScenarioDraft {
  id: string; name: string;
  tef: Triple<string>; vuln: Triple<string>; primary: Triple<string>; secondary: Triple<string>;
  controls: ControlDraft[];
}
export interface Settings { dist: Dist; n: string; seed: string; appetite: string; partialPct: string }

export interface ApiControl { id: string; name: string; tef_red: number; vuln_red: number; lm_red: number; implemented: boolean; coverage: number }
export interface ApiScenario {
  id: string; name: string; tef: Triple<number>; vuln: Triple<number>; primary: Triple<number>; secondary: Triple<number>;
  controls: ApiControl[];
}
export interface SimulateRequest { scenario: ApiScenario; n: number; seed?: number; dist: Dist; appetite?: number }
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
