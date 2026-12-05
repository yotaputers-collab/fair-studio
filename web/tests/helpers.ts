import { vi } from 'vitest';
import type { Me, Member, Role } from '../src/types';

type Reply = { status?: number; body?: unknown };
type Handler = Reply | ((body: any) => Reply);
export interface Call { key: string; body: any; init: RequestInit }

/** Fake server: routes are "METHOD /api/path". Unknown routes fail the test loudly. */
export function mockApi(routes: Record<string, Handler>) {
  const calls: Call[] = [];
  const fn = vi.fn(async (url: string, init: RequestInit = {}) => {
    const key = `${init.method ?? 'GET'} ${url}`;
    const body = init.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ key, body, init });
    const h = routes[key];
    if (!h) return new Response(JSON.stringify({ detail: `unmocked ${key}` }), { status: 404 });
    const r = typeof h === 'function' ? h(body) : h;
    return new Response(JSON.stringify(r.body ?? {}), { status: r.status ?? 200 });
  });
  vi.stubGlobal('fetch', fn);
  return { fn, calls, count: (key: string) => calls.filter((c) => c.key === key).length };
}

export const me = (role: Role = 'analyst', extra: Partial<Me> = {}): Me => ({
  user: { id: 'u1', email: 'ada@example.test', name: 'Ada' },
  org: { id: 'o1', name: 'Federal Mortgage Bank', role },
  orgs: [{ id: 'o1', name: 'Federal Mortgage Bank', role }],
  must_change_password: false,
  ...extra,
});

export const member = (over: Partial<Member> = {}): Member => ({
  user_id: 'u2', email: 'bola@example.test', name: 'Bola', role: 'analyst', is_active: true, must_change_password: false, created_at: '2026-12-01T00:00:00Z', ...over,
});

export const signedOut = { status: 401, body: { detail: 'not signed in' } };
