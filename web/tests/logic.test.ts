import { describe, expect, it } from 'vitest';
import { naira, parseAmount, parseNumber, parsePercent } from '../src/format';
import { combine, reductionsFor } from '../src/controls';
import { buildRequest, validateScenario } from '../src/validation';
import { exampleScenario } from '../src/example';
import { simulate } from '../src/api';

describe('parsing', () => {
  it('reads amounts in several styles', () => {
    expect(parseAmount('30000000')).toBe(30000000);
    expect(parseAmount('30,000,000')).toBe(30000000);
    expect(parseAmount('₦30m')).toBe(30000000);
    expect(parseAmount('7.5M')).toBe(7500000);
    expect(parseAmount('1.5b')).toBe(1500000000);
    expect(parseAmount('12k')).toBe(12000);
    expect(parseAmount('abc')).toBeNull();
    expect(parseAmount('')).toBeNull();
    expect(parseAmount('-5')).toBeNull();
  });
  it('reads percentages and plain numbers', () => {
    expect(parsePercent('31')).toBe(0.31);
    expect(parsePercent('12%')).toBe(0.12);
    expect(parsePercent('x')).toBeNull();
    expect(parseNumber('1,250.5')).toBe(1250.5);
    expect(parseNumber('-1')).toBeNull();
  });
  it('formats naira like the design', () => {
    expect(naira(315.5e6)).toBe('₦316M');
    expect(naira(1.2983e9)).toBe('₦1.30B');
    expect(naira(9.1e6)).toBe('₦9.1M');
    expect(naira(12000)).toBe('₦12k');
  });
});

describe('controls', () => {
  it('combines like the workbook', () => {
    expect(combine([0.25, 0.2])).toBeCloseTo(0.4);
    const api = validateScenario(exampleScenario(), '50').scenario!;
    const cur = reductionsFor(api.controls, 'current');
    expect([cur.tef, cur.vuln, cur.lm].map((x) => +x.toFixed(4))).toEqual([0.325, 0.4, 0.4]);
    const pro = reductionsFor(api.controls, 'proposed');
    expect([pro.tef, pro.vuln, pro.lm].map((x) => +x.toFixed(4))).toEqual([0.703, 0.8848, 0.46]);
  });
});

describe('validation', () => {
  it('accepts the example and converts units', () => {
    const v = validateScenario(exampleScenario(), '50');
    expect(v.errors).toEqual({});
    expect(v.scenario!.vuln).toEqual([0.12, 0.31, 0.58]);
    expect(v.scenario!.primary).toEqual([30e6, 80e6, 250e6]);
    expect(v.scenario!.controls[2]).toMatchObject({ implemented: true, coverage: 1 });
  });
  it('maps Partial to the chosen share', () => {
    const d = exampleScenario(); d.controls[0].status = 'partial';
    expect(validateScenario(d, '40').scenario!.controls[0]).toMatchObject({ implemented: true, coverage: 0.4 });
  });
  it('explains ordering and range problems on the right field', () => {
    const d = exampleScenario(); d.tef = ['30', '24', '52']; d.vuln = ['12', '31', '150']; d.primary = ['x', '80m', '250m'];
    const { errors, scenario } = validateScenario(d, '50');
    expect(scenario).toBeUndefined();
    expect(errors['tef.1']).toMatch(/cannot be below the minimum/);
    expect(errors['vuln.2']).toMatch(/above 100%/);
    expect(errors['primary.0']).toMatch(/amount/);
  });
  it('needs a name and warns when a range is flat', () => {
    const d = exampleScenario(); d.name = ' '; d.secondary = ['0', '0', '0'];
    const v = validateScenario(d, '50');
    expect(v.errors.name).toBeTruthy();
    d.name = 'x';
    expect(validateScenario(d, '50').warnings[0]).toMatch(/no uncertainty/);
  });
  it('checks run settings', () => {
    const sc = validateScenario(exampleScenario(), '50').scenario!;
    const base = { dist: 'triangular' as const, n: '10000', seed: '', appetite: '50m', partialPct: '50' };
    expect(buildRequest(sc, base).request).toMatchObject({ n: 10000, appetite: 50e6, dist: 'triangular' });
    expect(buildRequest(sc, { ...base, n: '5' }).errors['settings.n']).toBeTruthy();
    expect(buildRequest(sc, { ...base, seed: '-3' }).errors['settings.seed']).toBeTruthy();
  });
});

describe('api client', () => {
  const req = buildRequest(validateScenario(exampleScenario(), '50').scenario!, { dist: 'triangular', n: '1000', seed: '', appetite: '', partialPct: '50' }).request!;
  const reply = (status: number, body: unknown) => (() => Promise.resolve(new Response(JSON.stringify(body), { status }))) as unknown as typeof fetch;
  it('returns results', async () => {
    expect((await simulate(req, reply(200, { seed: 7 }))).seed).toBe(7);
  });
  it('turns failures into plain messages', async () => {
    await expect(simulate(req, reply(401, {}))).rejects.toThrow(/session has ended/);
    await expect(simulate(req, reply(403, { detail: 'Your role does not allow this' }))).rejects.toThrow(/role does not allow/);
    await expect(simulate(req, reply(503, {}))).rejects.toThrow(/not ready/);
    await expect(simulate(req, reply(422, { detail: [{ msg: 'bad range' }] }))).rejects.toThrow(/bad range/);
    await expect(simulate(req, reply(500, {}))).rejects.toThrow(/server/);
    await expect(simulate(req, (() => Promise.reject(new Error('x'))) as unknown as typeof fetch)).rejects.toThrow(/Cannot reach/);
  });
});
