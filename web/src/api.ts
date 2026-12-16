import type { AgentTrace, Control, ControlEffect, Dashboard, Health, ImportJob, ImportJobRow, Me, Member, OrgSettings, RiskCandidate, RiskProject, Role, RunRow, SavePayload, SavedRun, ScenarioDetail, ScenarioRow, ScenarioSuggestion } from './types';

export class ApiError extends Error {}
/** The session has ended (or never started): the person must sign in again. */
export class AuthError extends ApiError {}

function describe(detail: unknown): string {
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    return detail.map((d) => (d && typeof d === 'object' && 'msg' in d ? String((d as { msg: unknown }).msg) : String(d))).join('; ');
  }
  return 'The request was not accepted';
}

/** Build a query string. Empty values are left out, so a missing project means "every project". */
function qs(params: Record<string, string | boolean | null | undefined>): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    // Leave out empty values and false flags: the server treats both as "no filter".
    if (v === null || v === undefined || v === '' || v === false) continue;
    p.set(k, String(v));
  }
  const s = p.toString();
  return s ? `?${s}` : '';
}

interface Options { fetchImpl?: typeof fetch; keepOn401?: boolean }

/** All calls go through here: same-origin cookie, and the header that proves the request came from this app. */
export async function request<T>(method: string, path: string, body?: unknown, opts: Options = {}): Promise<T> {
  const f = opts.fetchImpl ?? fetch;
  let res: Response;
  try {
    res = await f(`/api${path}`, {
      method,
      headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'fairstudio' },
      credentials: 'same-origin',
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError('Cannot reach the server. Check that it is running and try again.');
  }
  if (res.ok) return (await res.json()) as T;
  const detail = ((await res.json().catch(() => ({}))) as { detail?: unknown }).detail;
  if (res.status === 401 && !opts.keepOn401) throw new AuthError('Your session has ended. Please sign in again.');
  if (res.status === 403 && detail === 'password_change_required') throw new ApiError('Choose a new password first.');
  if (res.status === 403 && typeof detail === 'string' && detail.startsWith('Your role')) throw new ApiError('Your role does not allow this.');
  if (res.status === 422 && Array.isArray(detail)) throw new ApiError(`Some inputs were not accepted: ${describe(detail)}`);
  if ([400, 401, 403, 409, 422, 429].includes(res.status)) throw new ApiError(describe(detail));
  if (res.status === 503) throw new ApiError('The service is not ready (database or settings). Ask your administrator to check it.');
  // A server error that names its cause (for example the model provider's reply) is shown as it is.
  if (res.status >= 500 && typeof detail === 'string' && detail.trim()) throw new ApiError(detail);
  throw new ApiError(`Something went wrong on the server (${res.status}). Please try again.`);
}

export const getMe = () => request<Me>('GET', '/auth/me');
export const login = (email: string, password: string) => request<Me>('POST', '/auth/login', { email, password }, { keepOn401: true });
export const logout = () => request<{ status: string }>('POST', '/auth/logout');
export const switchOrg = (orgId: string) => request<Me>('POST', '/auth/switch-org', { org_id: orgId });
export const changePassword = (current_password: string, new_password: string) =>
  request<{ status: string }>('POST', '/auth/change-password', { current_password, new_password });

export const listMembers = () => request<Member[]>('GET', '/orgs/current/members');
export const addMember = (m: { email: string; name: string; role: Role; initial_password?: string }) =>
  request<Member>('POST', '/orgs/current/members', m);
export const updateMember = (id: string, patch: { role?: Role; is_active?: boolean }) =>
  request<Member>('PATCH', `/orgs/current/members/${id}`, patch);
export const resetPassword = (id: string, initial_password: string) =>
  request<{ status: string }>('POST', `/orgs/current/members/${id}/reset-password`, { initial_password });

// ---- platform owner: manages organisations outside every organisation -------------------------------------------------
export interface PlatformUser { id: string; email: string; name: string }
export interface PlatformOrg { id: string; name: string; created_at: string; people: number; projects: number }
export const platformMe = () => request<{ user: PlatformUser }>('GET', '/platform/auth/me');
export const platformLogin = (email: string, password: string) =>
  request<{ user: PlatformUser }>('POST', '/platform/auth/login', { email, password }, { keepOn401: true });
export const platformLogout = () => request<{ status: string }>('POST', '/platform/auth/logout');
export const listOrganisations = () => request<PlatformOrg[]>('GET', '/platform/orgs');

export interface NewOrgInput { name: string; admin_email: string; admin_name: string; initial_password?: string }
export interface NewOrgResult { org_id: string; name: string; new_user: boolean; admin: Member }
export const createOrganisation = (o: NewOrgInput) => request<NewOrgResult>('POST', '/platform/orgs', o);
export const deleteOrganisation = (id: string, confirm_name: string) =>
  request<{ status: string }>('DELETE', `/platform/orgs/${id}`, { confirm_name });

export const getSettings = () => request<OrgSettings>('GET', '/orgs/current/settings');
export const putSettings = (s: OrgSettings) => request<OrgSettings>('PUT', '/orgs/current/settings', s);

export type ControlInput = Partial<Pick<Control, 'code' | 'name' | 'description' | 'status' | 'tef_red' | 'vuln_red' | 'lm_red' | 'coverage' | 'cost' | 'archived'>> & { project_id?: string };
/** The control library of one project. A null project asks for every project of the organisation. */
export const listControls = (projectId: string | null, includeArchived = false) =>
  request<Control[]>('GET', `/controls${qs({ project_id: projectId, include_archived: includeArchived })}`);
export const createControl = (c: ControlInput & { code: string; name: string }) => request<Control>('POST', '/controls', c);
export const patchControl = (id: string, c: ControlInput) => request<Control>('PATCH', `/controls/${id}`, c);

/** The risk register of one project. A null project asks for every project of the organisation. */
export const listScenarios = (projectId: string | null, includeArchived = false) =>
  request<ScenarioRow[]>('GET', `/scenarios${qs({ project_id: projectId, include_archived: includeArchived })}`);
export const getScenario = (id: string) => request<ScenarioDetail>('GET', `/scenarios/${id}`);
export const createScenario = (p: SavePayload) => request<ScenarioDetail>('POST', '/scenarios', p);
export const saveScenario = (id: string, p: SavePayload) => request<ScenarioDetail>('PUT', `/scenarios/${id}`, p);
export const duplicateScenario = (id: string) => request<ScenarioDetail>('POST', `/scenarios/${id}/duplicate`);
export const archiveScenario = (id: string, archived: boolean) => request<ScenarioDetail>('PATCH', `/scenarios/${id}`, { archived });
export const runScenario = (id: string, o: { n?: number; seed?: number; dist?: string; appetite?: number }) => request<SavedRun>('POST', `/scenarios/${id}/run`, o);
export const listRuns = (id: string) => request<RunRow[]>('GET', `/scenarios/${id}/runs`);
export const getRun = (id: string, runId: string) => request<SavedRun>('GET', `/scenarios/${id}/runs/${runId}`);

export const getDashboard = (projectId: string | null, includeDrafts?: boolean) =>
  request<Dashboard>('GET', `/dashboard${qs({ project_id: projectId, include_drafts: includeDrafts })}`);

// ---- risk projects: one complete assessment each, for one year -------------------------------------------------------
export interface RiskProjectInput { name: string; year: number; risk_score: number; note: string }
export const listRiskProjects = () => request<RiskProject[]>('GET', '/risk-projects');
export const createRiskProject = (p: RiskProjectInput) => request<RiskProject>('POST', '/risk-projects', p);
export const updateRiskProject = (id: string, p: Partial<RiskProjectInput>) =>
  request<RiskProject>('PATCH', `/risk-projects/${id}`, p);
export const deleteRiskProject = (id: string) => request<{ status: string }>('DELETE', `/risk-projects/${id}`);

export const getCtx = () => request;

// ---- review workflow -------------------------------------------------------------------------------------------------
export const submitScenario = (id: string) => request<ScenarioDetail>('POST', `/scenarios/${id}/submit`);
export const reviewScenario = (id: string, decision: 'approved' | 'changes_requested' | 'rejected', comment = '') =>
  request<ScenarioDetail>('POST', `/scenarios/${id}/review`, { decision, comment });

// ---- evidence library ------------------------------------------------------------------------------------------------
export interface EvidenceRow {
  id: string; title: string; type: string | null; publisher: string | null; year: number | null;
  url: string | null; reliability: string | null; added_at: string; added_by: string;
}
export const listEvidence = () => request<EvidenceRow[]>('GET', '/evidence');

// ---- organisation context and assets ---------------------------------------------------------------------------------
export interface OrgContext {
  sector: string; size_band: string; countries: string; regulations: string; crown_jewels: string; notes: string;
  updated_at: string | null; updated_by: string;
}
export type OrgContextInput = Omit<OrgContext, 'updated_at' | 'updated_by'>;
export const getOrgContext = () => request<OrgContext>('GET', '/orgs/current/context');
export const putOrgContext = (c: OrgContextInput) => request<OrgContext>('PUT', '/orgs/current/context', c);

export interface Asset {
  id: string; name: string; criticality: string; data_held: string; exposure: string | null;
  notes: string; archived: boolean; updated_at: string;
}
export interface AssetInput {
  name: string; criticality: string; data_held: string; exposure: string | null; notes: string;
}
export const listAssets = (includeArchived = false) => request<Asset[]>('GET', `/assets${includeArchived ? '?include_archived=true' : ''}`);
export const createAsset = (a: AssetInput) => request<Asset>('POST', '/assets', a);
export const patchAsset = (id: string, a: Partial<AssetInput> & { archived?: boolean }) => request<Asset>('PATCH', `/assets/${id}`, a);

// ---- AI settings -----------------------------------------------------------------------------------------------------
export interface AiStatus {
  model: { provider: string; model: string; base_url: string; api_key_set: boolean; ready: boolean; missing: string[] };
  search: { provider: string; api_key_set: boolean; ready: boolean; missing: string[] };
  settings_file: string; saved_on_page: boolean; model_providers: string[]; search_providers: string[];
}
export interface AiSettingsInput {
  model_provider: string; model_name: string; model_base_url: string; model_api_key: string | null;
  search_provider: string; tavily_api_key: string | null;
}
export const getAiSettings = () => request<AiStatus>('GET', '/ai/settings');
export const putAiSettings = (s: AiSettingsInput) => request<AiStatus>('PUT', '/ai/settings', s);

// ---- AI suggestions --------------------------------------------------------------------------------------------------
export interface AiBasis {
  source_type: string; reference: string; note: string; url: string; retrieved_at: string;
}
export interface AiSuggestion {
  kind: string; target: string; value: unknown; confidence: string; basis: AiBasis[]; gaps: string[];
}
export interface AiChange {
  id: number; tool: string; status: 'pending' | 'approved' | 'rejected';
  args: Record<string, unknown>; reason: string; scenario_code: string;
  result: Record<string, unknown> | null; proposed_by: string; created_at: string;
  decided_by: string | null; decided_at: string | null;
}
export interface AiSuggestResult {
  inputs: ScenarioSuggestion[];
  control_effects: ControlEffect[];
  messages: string[]; suggestions: AiSuggestion[]; rejected: { target: string; reason: string }[];
  pending: AiChange[]; denied: { tool: string; reason: string }[]; search_ready: boolean;
}
/** inputs: the four risk ranges. controls: NIST controls to add. control_effect: the effect of one control. */
export type SuggestFocus = 'inputs' | 'controls' | 'control_effect';
export const suggestInputs = (scenarioId: string, focus: SuggestFocus = 'inputs', controlId?: string) =>
  request<AiSuggestResult>('POST', '/ai/suggest', { scenario_id: scenarioId, focus, control_id: controlId ?? null });

// ---- control effects for one scenario ----------------------------------------------------------------------------------
export const listControlEffects = (scenarioId: string) =>
  request<ControlEffect[]>('GET', `/scenarios/${scenarioId}/control-effects`);
export const acceptControlEffect = (id: number) =>
  request<ControlEffect[]>('POST', `/ai/control-effects/${id}/accept`);
export const rejectControlEffect = (id: number) =>
  request<ControlEffect[]>('POST', `/ai/control-effects/${id}/reject`);
export const attachControlEvidence = (scenarioId: string, controlId: string, evidenceId: string) =>
  request<{ id: string; title: string; url: string | null }[]>('POST', `/scenarios/${scenarioId}/controls/${controlId}/evidence`, { evidence_id: evidenceId });
export const detachControlEvidence = (scenarioId: string, controlId: string, evidenceId: string) =>
  request<{ id: string; title: string; url: string | null }[]>('DELETE', `/scenarios/${scenarioId}/controls/${controlId}/evidence/${evidenceId}`);

// ---- AI suggestions for the four inputs (stored, one row per factor) ---------------------------------------------------
export const listSuggestions = (scenarioId: string) =>
  request<ScenarioSuggestion[]>('GET', `/scenarios/${scenarioId}/suggestions`);
export const acceptSuggestion = (id: number) =>
  request<ScenarioSuggestion[]>('POST', `/ai/suggestions/${id}/accept`);
export const rejectSuggestion = (id: number) =>
  request<ScenarioSuggestion[]>('POST', `/ai/suggestions/${id}/reject`);
/** Accept an AI-filled value as it is, without changing the numbers. */
export const acceptAiValue = (scenarioId: string, factor: string) =>
  request<ScenarioDetail>('POST', `/scenarios/${scenarioId}/factors/${factor}/accept`);

// ---- risks the AI suggests for the register ---------------------------------------------------------------------------
export interface RiskSuggestResult { candidates: RiskCandidate[]; messages: string[]; denied: { tool: string; reason: string }[]; search_ready: boolean }
export const suggestRisks = (projectId?: string | null) =>
  request<RiskSuggestResult>('POST', `/ai/suggest-risks${qs({ project_id: projectId })}`);
export const listRiskCandidates = () => request<RiskCandidate[]>('GET', '/risk-candidates');
export const draftRiskCandidate = (id: number, projectId?: string | null) =>
  request<ScenarioDetail>('POST', `/risk-candidates/${id}/draft${qs({ project_id: projectId })}`);
export const dismissRiskCandidate = (id: number) => request<RiskCandidate>('POST', `/risk-candidates/${id}/dismiss`);

// ---- health checks for one scenario -----------------------------------------------------------------------------------
export const getHealth = (scenarioId: string) => request<Health>('GET', `/scenarios/${scenarioId}/health`);

// ---- NIST control catalogue ------------------------------------------------------------------------------------------
export interface NistControl {
  id: string; name: string; family: string; tef_red: number; vuln_red: number; lm_red: number; why: string;
}
export const listNistControls = (scenarioId?: string) =>
  request<NistControl[]>('GET', `/ai/nist-controls${scenarioId ? `?scenario_id=${encodeURIComponent(scenarioId)}` : ''}`);

// ---- AI proposals -----------------------------------------------------------------------------------------------------
export const listAiChanges = (status?: 'pending' | 'approved' | 'rejected') =>
  request<AiChange[]>('GET', `/ai/changes${status ? `?status=${status}` : ''}`);
export const approveAiChange = (id: number) => request<AiChange>('POST', `/ai/changes/${id}/approve`);
export const rejectAiChange = (id: number) => request<AiChange>('POST', `/ai/changes/${id}/reject`);

// ---- AI skills -------------------------------------------------------------------------------------------------------
export interface Skill { name: string; description: string; tools: string[] }
export const listSkills = () => request<Skill[]>('GET', '/skills');

// ---- agent workspace --------------------------------------------------------------------------------------------------
export interface AgentAskResult {
  messages: string[]; suggestions: AiSuggestion[]; pending: AiChange[]; trace: AgentTrace[];
  denied: { tool: string; reason: string }[]; search_ready: boolean;
}
export const askAgent = (question: string, scenarioId?: string | null, projectId?: string | null) =>
  request<AgentAskResult>('POST', '/agent/ask', { question, scenario_id: scenarioId ?? null, project_id: projectId ?? null });

// ---- setup and workbook import -----------------------------------------------------------------------------------------
export const createImport = (filename: string, content_base64: string) =>
  request<ImportJob>('POST', '/imports', { filename, content_base64 });
export const listImports = () => request<ImportJobRow[]>('GET', '/imports');
export const getImport = (id: number) => request<ImportJob>('GET', `/imports/${id}`);
export const saveImportStep = (id: number, step: number) => request<ImportJob>('PATCH', `/imports/${id}`, { step });
export const runImport = (id: number) => request<ImportJob>('POST', `/imports/${id}/import`);