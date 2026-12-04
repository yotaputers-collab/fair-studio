import type { SimulateRequest, SimulateResponse } from './types';

export class ApiError extends Error {}

function describe(detail: unknown): string {
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    return detail.map((d) => (d && typeof d === 'object' && 'msg' in d ? String((d as { msg: unknown }).msg) : String(d))).join('; ');
  }
  return 'The request was not accepted';
}

export async function simulate(req: SimulateRequest, fetchImpl: typeof fetch = fetch): Promise<SimulateResponse> {
  let res: Response;
  try {
    res = await fetchImpl('/api/simulate', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(req) });
  } catch {
    throw new ApiError('Cannot reach the server. Check that it is running and try again.');
  }
  if (res.ok) return (await res.json()) as SimulateResponse;
  if (res.status === 401 || res.status === 503) throw new ApiError('The service is not set up correctly (access key). Ask your administrator to check it.');
  if (res.status === 422) {
    const body = await res.json().catch(() => ({}));
    throw new ApiError(`Some inputs were not accepted: ${describe((body as { detail?: unknown }).detail)}`);
  }
  throw new ApiError(`Something went wrong on the server (${res.status}). Please try again.`);
}
