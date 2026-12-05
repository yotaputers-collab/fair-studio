import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it, vi } from 'vitest';
import App from '../src/App';
import { me, member, mockApi, signedOut } from './helpers';

afterEach(() => vi.unstubAllGlobals());
const click = (name: string | RegExp, role: 'button' = 'button') => userEvent.click(screen.getByRole(role, { name }));

it('shows the sign-in form when signed out, explains a wrong password, then signs in', async () => {
  const api = mockApi({
    'GET /api/auth/me': signedOut,
    'POST /api/auth/login': (b) => (b.password === 'Right-Password-1' ? { body: me('analyst') } : { status: 401, body: { detail: 'Email or password is incorrect' } }),
  });
  render(<App />);
  expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText('Email'), 'ada@example.test');
  await userEvent.type(screen.getByLabelText('Password'), 'wrong');
  await click('Sign in');
  expect(await screen.findByText('Email or password is incorrect')).toBeInTheDocument();
  await userEvent.clear(screen.getByLabelText('Password'));
  await userEvent.type(screen.getByLabelText('Password'), 'Right-Password-1');
  await click('Sign in');
  expect(await screen.findByText('Federal Mortgage Bank')).toBeInTheDocument();
  expect(screen.getByText('Your role: Analyst')).toBeInTheDocument();
  expect(api.calls.find((c) => c.key === 'POST /api/auth/login')!.init.headers).toMatchObject({ 'X-Requested-With': 'fairstudio' });
});

it('needs both fields before it even asks the server', async () => {
  const api = mockApi({ 'GET /api/auth/me': signedOut });
  render(<App />);
  await screen.findByRole('heading', { name: 'Sign in' });
  await click('Sign in');
  expect(screen.getByText('Enter your email and password.')).toBeInTheDocument();
  expect(api.count('POST /api/auth/login')).toBe(0);
});

it('makes a new user choose their own password before anything else', async () => {
  let changed = false;
  const api = mockApi({
    'GET /api/auth/me': () => ({ body: me('analyst', { must_change_password: !changed }) }),
    'POST /api/auth/change-password': () => { changed = true; return { body: { status: 'ok' } }; },
  });
  render(<App />);
  expect(await screen.findByRole('heading', { name: 'Choose your own password' })).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText('Temporary password'), 'Temporary-Pass-7391');
  await userEvent.type(screen.getByLabelText(/New password/), 'short');
  await userEvent.type(screen.getByLabelText('Repeat the new password'), 'short');
  await click('Save new password');
  expect(screen.getByRole('alert')).toHaveTextContent('Use at least 12 characters for the new password.');
  await userEvent.clear(screen.getByLabelText(/New password/)); await userEvent.type(screen.getByLabelText(/New password/), 'Brand-New-Secret-77');
  await userEvent.clear(screen.getByLabelText('Repeat the new password')); await userEvent.type(screen.getByLabelText('Repeat the new password'), 'Different-Secret-77');
  await click('Save new password');
  expect(screen.getByText('The two new passwords do not match.')).toBeInTheDocument();
  expect(api.count('POST /api/auth/change-password')).toBe(0);
  await userEvent.clear(screen.getByLabelText('Repeat the new password')); await userEvent.type(screen.getByLabelText('Repeat the new password'), 'Brand-New-Secret-77');
  await click('Save new password');
  expect(await screen.findByRole('heading', { name: 'New scenario' })).toBeInTheDocument();
  expect(api.calls.find((c) => c.key === 'POST /api/auth/change-password')!.body).toEqual({ current_password: 'Temporary-Pass-7391', new_password: 'Brand-New-Secret-77' });
});

it('hides what a viewer cannot do and says why', async () => {
  mockApi({ 'GET /api/auth/me': { body: me('viewer') } });
  render(<App />);
  await screen.findByText('Your role: Viewer');
  expect(screen.getByRole('button', { name: 'Org & users' })).toBeDisabled();
  await click(/Load example/);
  for (let i = 0; i < 3; i++) await click('Next');
  expect(screen.getByRole('button', { name: 'Run simulation' })).toBeDisabled();
  expect(screen.getByText(/Your role \(Viewer\) cannot run simulations/)).toBeInTheDocument();
});

it('lets an admin manage people and shows the reason when a change is refused', async () => {
  const api = mockApi({
    'GET /api/auth/me': { body: me('admin') },
    'GET /api/orgs/current/members': { body: [member({ user_id: 'u1', email: 'ada@example.test', name: 'Ada', role: 'admin' }), member()] },
    'PATCH /api/orgs/current/members/u2': { body: member({ role: 'viewer' }) },
    'PATCH /api/orgs/current/members/u1': { status: 409, body: { detail: 'An organisation needs at least one active admin' } },
    'POST /api/orgs/current/members': (b) => (b.email === 'dup@example.test' ? { status: 409, body: { detail: 'That person is already a member of this organisation' } } : { status: 201, body: member({ user_id: 'u3', email: b.email }) }),
  });
  render(<App />);
  await screen.findByText('Your role: Admin');
  await click('Org & users');
  expect(await screen.findByText('bola@example.test')).toBeInTheDocument();
  expect(screen.getByText('You')).toBeInTheDocument();
  await userEvent.selectOptions(screen.getByLabelText('Role for bola@example.test'), 'viewer');
  expect(api.calls.find((c) => c.key === 'PATCH /api/orgs/current/members/u2')!.body).toEqual({ role: 'viewer' });
  await userEvent.selectOptions(screen.getByLabelText('Role for ada@example.test'), 'viewer');
  expect(await screen.findByText('An organisation needs at least one active admin')).toBeInTheDocument();

  const form = within(screen.getByRole('form', { name: 'Add a person' }));
  await userEvent.type(form.getByLabelText('Email'), 'dup@example.test');
  await userEvent.click(form.getByRole('button', { name: 'Add person' }));
  expect(await screen.findByText('That person is already a member of this organisation')).toBeInTheDocument();
  await userEvent.clear(form.getByLabelText('Email')); await userEvent.type(form.getByLabelText('Email'), 'new@example.test');
  await userEvent.type(form.getByLabelText(/Temporary password/), 'Temporary-Pass-7391');
  await userEvent.click(form.getByRole('button', { name: 'Add person' }));
  await vi.waitFor(() => expect(api.calls.find((c) => c.body?.email === 'new@example.test')!.body).toMatchObject({ role: 'analyst', initial_password: 'Temporary-Pass-7391' }));
});

it('switches organisation and shows the role there', async () => {
  const two = me('admin', { orgs: [{ id: 'o1', name: 'Federal Mortgage Bank', role: 'admin' }, { id: 'o2', name: 'Second Bank', role: 'viewer' }] });
  const api = mockApi({
    'GET /api/auth/me': { body: two },
    'POST /api/auth/switch-org': (b) => ({ body: { ...two, org: two.orgs.find((o) => o.id === b.org_id) } }),
  });
  render(<App />);
  await screen.findByText('Your role: Admin');
  await userEvent.selectOptions(screen.getByLabelText('Organisation'), 'o2');
  expect(await screen.findByText('Your role: Viewer')).toBeInTheDocument();
  expect(api.calls.find((c) => c.key === 'POST /api/auth/switch-org')!.body).toEqual({ org_id: 'o2' });
  expect(screen.getByRole('button', { name: 'Org & users' })).toBeDisabled();
});

it('returns to sign-in when the session ends in the middle of a run', async () => {
  mockApi({ 'GET /api/auth/me': { body: me('analyst') }, 'POST /api/simulate': signedOut });
  render(<App />);
  await screen.findByText('Your role: Analyst');
  await click(/Load example/);
  for (let i = 0; i < 3; i++) await click('Next');
  await click('Run simulation');
  expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
});

it('signs out, and reports a server that cannot be reached', async () => {
  const api = mockApi({ 'GET /api/auth/me': { body: me('analyst') }, 'POST /api/auth/logout': { body: { status: 'signed out' } } });
  const { unmount } = render(<App />);
  await screen.findByText('Your role: Analyst');
  await click('Sign out');
  expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
  expect(api.count('POST /api/auth/logout')).toBe(1);
  unmount();
  vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new Error('down'))));
  render(<App />);
  expect(await screen.findByText(/Cannot reach the server/)).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument();
});
