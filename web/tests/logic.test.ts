import { describe, expect, it } from 'vitest';
import { amountText, naira, parseAmount, parseNumber, parsePercent, pctText, pctTrim } from '../src/format';
import { combine, reductionsFor } from '../src/controls';
import { blankDraft, validateDraft, validateRunOptions } from '../src/validation';
import { request, ApiError, AuthError } from '../src/api';

const filled = () => ({
  ...blankDraft(), name: 'Phishing', tef: ['8', '24', '52'], vuln: ['12', '31', '58'], primary: ['30m', '80m', '250m'], secondary: ['7.5m', '12m', '34m'],
}) as ReturnType<typeof blankDraft>;

describe('parsing and formatting', () => {
  it('reads amounts, percentages and numbers', () => {
    expect(parseAmount('30,000,000')).toBe(30000000); expect(parseAmount('₦30m')).toBe(30000000); expect(parseAmount('7.5M')).toBe(7500000);
    expect(parseAmount('1.5b')).toBe(1500000000); expect(parseAmount('12k')).toBe(12000); expect(parseAmount('abc')).toBeNull(); expect(parseAmount('-5')).toBeNull();
    expect(parsePercent('31')).toBe(0.31); expect(parsePercent('12%')).toBe(0.12); expect(parsePercent('x')).toBeNull();
    expect(parseNumber('1,250.5')).toBe(1250.5); expect(parseNumber('-1')).toBeNull();
  });
  it('writes amounts and percentages back the way people type them', () => {
    for (const x of [30e6, 7.5e6, 250e6, 12e6, 1.5e9, 12000, 950, 34e6, 2e9, 1234567]) expect(parseAmount(amountText(x))).toBe(x);
    expect(amountText(7.5e6)).toBe('7.5m'); expect(amountText(5e7)).toBe('50m'); expect(pctText(0.45)).toBe('45'); expect(pctText(0.0625)).toBe('6.25');
    expect(parsePercent(pctText(0.31))).toBe(0.31);
    expect(naira(315.5e6)).toBe('₦316M'); expect(naira(1.2983e9)).toBe('₦1.30B'); expect(naira(9.1e6)).toBe('₦9.1M'); expect(naira(12000)).toBe('₦12k');
    expect(pctTrim(0.32499999999999996)).toBe('32.5%'); expect(pctTrim(0.4)).toBe('40%');
  });
});

describe('controls', () => {
  const c = (tef: number, vuln: number, lm: number, status: 'implemented' | 'partial' | 'not_implemented' = 'implemented', coverage: number | null = null) => ({ tef, vuln, lm, status, coverage });
  it('combines like the workbook', () => {
    expect(combine([0.25, 0.2])).toBeCloseTo(0.4);
    const items = [c(0.45, 0.2, 0.1, 'not_implemented'), c(0, 0.7, 0, 'not_implemented'), c(0.25, 0.25, 0), c(0.2, 0.2, 0, 'not_implemented'), c(0.1, 0.2, 0.4)];
    const now = reductionsFor(items, 0.5, 'current'), all = reductionsFor(items, 0.5, 'proposed');
    expect([now.tef, now.vuln, now.lm].map((x) => +x.toFixed(4))).toEqual([0.325, 0.4, 0.4]);
    expect([all.tef, all.vuln, all.lm].map((x) => +x.toFixed(4))).toEqual([0.703, 0.8848, 0.46]);
  });
  it('counts partly implemented controls for their share today and in full in the proposed case', () => {
    const items = [c(0, 0.4, 0, 'partial'), c(0, 0.5, 0, 'not_implemented')];
    expect(reductionsFor(items, 0.5, 'current').vuln).toBeCloseTo(0.2);
    expect(reductionsFor([c(0, 0.4, 0, 'partial', 0.25)], 0.5, 'current').vuln).toBeCloseTo(0.1);   // the control's own share wins
    expect(reductionsFor(items, 0.5, 'proposed').vuln).toBeCloseTo(1 - 0.6 * 0.5);
  });
});

describe('validation', () => {
  it('turns a filled form into the values the server stores', () => {
    const v = validateDraft(filled());
    expect(v.errors).toEqual({});
    expect(v.payload).toMatchObject({ name: 'Phishing', vuln: [0.12, 0.31, 0.58], primary: [30e6, 80e6, 250e6], secondary: [7.5e6, 12e6, 34e6], controls: [] });
    expect(v.payload!.code).toBeUndefined();
  });
  it('treats a blank control effect as "use the library value"', () => {
    const d = filled(); d.controls = [{ control_id: 'c1', tef: '', vuln: '50', lm: ' ', note: ' only half ' }];
    expect(validateDraft(d).payload!.controls).toEqual([{ control_id: 'c1', tef_red: null, vuln_red: 0.5, lm_red: null, note: 'only half' }]);
    d.controls[0].vuln = '150';
    expect(validateDraft(d).errors['controls.0.vuln']).toMatch(/library value/);
  });
  it('explains problems on the right field', () => {
    const d = filled(); d.tef = ['30', '24', '52']; d.vuln = ['12', '31', '150']; d.primary = ['x', '80m', '250m']; d.name = ' ';
    const { errors, payload } = validateDraft(d);
    expect(payload).toBeUndefined();
    expect(errors['tef.1']).toMatch(/cannot be below the minimum/); expect(errors['vuln.2']).toMatch(/above 100%/); expect(errors['primary.0']).toMatch(/amount/); expect(errors.name).toBeTruthy();
  });
  it('warns when a range is flat and checks run options', () => {
    const d = filled(); d.secondary = ['0', '0', '0'];
    expect(validateDraft(d).warnings[0]).toMatch(/no uncertainty/);
    expect(validateRunOptions({ dist: 'triangular', n: '10000', seed: '', appetite: '50m' })).toMatchObject({ n: 10000, appetite: 50e6, errors: {} });
    expect(validateRunOptions({ dist: 'triangular', n: '5', seed: '-3', appetite: 'x' }).errors).toMatchObject({ 'settings.n': expect.any(String), 'settings.seed': expect.any(String), 'settings.appetite': expect.any(String) });
  });
});

describe('api client', () => {
  const reply = (status: number, body: unknown) => (() => Promise.resolve(new Response(JSON.stringify(body), { status }))) as unknown as typeof fetch;
  it('returns results and sends the protective header and cookie', async () => {
    let seen: RequestInit = {};
    const f = ((_: string, init: RequestInit) => { seen = init; return Promise.resolve(new Response('{"ok":1}')); }) as unknown as typeof fetch;
    expect(await request('POST', '/x', { a: 1 }, { fetchImpl: f })).toEqual({ ok: 1 });
    expect(seen.headers).toMatchObject({ 'X-Requested-With': 'fairstudio' }); expect(seen.credentials).toBe('same-origin');
  });
  it('turns failures into plain messages', async () => {
    await expect(request('GET', '/x', undefined, { fetchImpl: reply(401, {}) })).rejects.toThrow(AuthError);
    await expect(request('GET', '/x', undefined, { fetchImpl: reply(401, { detail: 'Email or password is incorrect' }), keepOn401: true })).rejects.toThrow('Email or password is incorrect');
    await expect(request('GET', '/x', undefined, { fetchImpl: reply(403, { detail: 'Your role does not allow this' }) })).rejects.toThrow(/role does not allow/);
    await expect(request('GET', '/x', undefined, { fetchImpl: reply(409, { detail: 'Someone else changed this scenario' }) })).rejects.toThrow('Someone else changed this scenario');
    await expect(request('GET', '/x', undefined, { fetchImpl: reply(422, { detail: [{ msg: 'bad range' }] }) })).rejects.toThrow(/bad range/);
    await expect(request('GET', '/x', undefined, { fetchImpl: reply(503, {}) })).rejects.toThrow(/not ready/);
    await expect(request('GET', '/x', undefined, { fetchImpl: reply(500, {}) })).rejects.toThrow(/server/);
    await expect(request('GET', '/x', undefined, { fetchImpl: (() => Promise.reject(new Error('x'))) as unknown as typeof fetch })).rejects.toThrow(ApiError);
  });
});
