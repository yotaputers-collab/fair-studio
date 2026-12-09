import { FormEvent, useCallback, useEffect, useState } from 'react';
import { ApiError, AuthError, createAsset, getOrgContext, listAssets, patchAsset, putOrgContext } from './api';
import type { Asset, AssetInput, OrgContextInput } from './api';
import { Card, ErrorText } from './components';

const BANDS: [string, string][] = [['', 'Not set'], ['micro', 'Micro (1 to 9 people)'], ['small', 'Small (10 to 49)'],
  ['medium', 'Medium (50 to 249)'], ['large', 'Large (250 to 999)'], ['enterprise', 'Enterprise (1,000 or more)']];
const CRITICALITY: [string, string][] = [['', 'Not set'], ['low', 'Low'], ['medium', 'Medium'], ['high', 'High'], ['critical', 'Critical']];
const EXPOSURE: [string, string][] = [['', 'Not set'], ['internal', 'Internal only'], ['internet_facing', 'Internet facing'],
  ['vendor_hosted', 'Vendor hosted']];
const label = (pairs: [string, string][], v: string) => pairs.find(([k]) => k === v)?.[1] ?? 'Not set';

const blankProfile: OrgContextInput = { sector: '', size_band: '', countries: '', regulations: '', crown_jewels: '', notes: '' };
type AssetForm = { name: string; criticality: string; data_held: string; exposure: string; notes: string };
const blankAsset: AssetForm = { name: '', criticality: '', data_held: '', exposure: '', notes: '' };
const toAssetForm = (a: Asset): AssetForm =>
  ({ name: a.name, criticality: a.criticality, data_held: a.data_held, exposure: a.exposure ?? '', notes: a.notes });

interface Props { canEdit: boolean; onSessionEnded: () => void }

export default function ContextAssetsPage({ canEdit, onSessionEnded }: Props) {
  const [profile, setProfile] = useState<OrgContextInput>(blankProfile);
  const [assets, setAssets] = useState<Asset[] | null>(null);
  const [showArchived, setShowArchived] = useState(false);
  const [editing, setEditing] = useState<string | 'new' | null>(null);
  const [af, setAf] = useState<AssetForm>(blankAsset);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState('');

  const fail = useCallback((e: unknown) => {
    if (e instanceof AuthError) { onSessionEnded(); return ''; }
    return e instanceof ApiError ? e.message : 'Something went wrong. Please try again.';
  }, [onSessionEnded]);

  const loadProfile = useCallback(async () => {
    try {
      const p = await getOrgContext();
      setProfile({ sector: p.sector, size_band: p.size_band, countries: p.countries, regulations: p.regulations,
        crown_jewels: p.crown_jewels, notes: p.notes });
    } catch (e) { setMessage(fail(e)); }
  }, [fail]);

  const loadAssets = useCallback(async () => {
    try { setAssets(await listAssets(showArchived)); } catch (e) { setMessage(fail(e)); }
  }, [showArchived, fail]);

  useEffect(() => { void loadProfile(); }, [loadProfile]);
  useEffect(() => { void loadAssets(); }, [loadAssets]);

  async function saveProfile(e: FormEvent) {
    e.preventDefault();
    setMessage(''); setErrors({});
    try { await putOrgContext(profile); setMessage('Organisation context saved. AI suggestions use it from the next run.'); }
    catch (err) { setErrors({ profile: fail(err) }); }
  }

  async function saveAsset(e: FormEvent) {
    e.preventDefault();
    setMessage('');
    const errs: Record<string, string> = {};
    if (!af.name.trim()) errs.name = 'Give the asset a name, for example Payments API';
    setErrors(errs);
    if (Object.keys(errs).length) return;
    const body: AssetInput = { name: af.name.trim(), criticality: af.criticality, data_held: af.data_held.trim(),
      exposure: af.exposure === '' ? null : af.exposure, notes: af.notes.trim() };
    try {
      if (editing === 'new') await createAsset(body); else if (editing) await patchAsset(editing, body);
      setEditing(null); setAf(blankAsset); await loadAssets();
    } catch (err) { setErrors({ asset: fail(err) }); }
  }

  async function archive(a: Asset, archived: boolean) {
    setMessage('');
    try { await patchAsset(a.id, { archived }); } catch (e) { setMessage(fail(e)); }
    await loadAssets();
  }

  const text = (id: string, k: keyof OrgContextInput, labelText: string, help?: string) => (
    <div>
      <label htmlFor={id}>{labelText}</label>
      <input id={id} value={profile[k]} readOnly={!canEdit} onChange={(e) => setProfile({ ...profile, [k]: e.target.value })} />
      {help && <div className="mu small">{help}</div>}
      <ErrorText id={`${id}-e`} text={errors[k]} />
    </div>
  );

  return (
    <>
      <div className="head"><div><h1>Context &amp; assets</h1>
        <p className="mu">Who your organisation is and what it depends on. AI suggestions use these facts as their basis.</p></div></div>
      {message && <div role="status" className="note">{message}</div>}

      <Card>
        <h2>Organisation context</h2>
        <p className="mu small">Short facts, not long text. The AI reads them with every suggestion and says which ones it used.</p>
        <form onSubmit={saveProfile} aria-label="Organisation context">
          <div className="triple">
            {text('cx-sector', 'sector', 'Sector', 'For example banking, health, government')}
            <div><label htmlFor="cx-size">Size</label>
              <select id="cx-size" value={profile.size_band} disabled={!canEdit}
                onChange={(e) => setProfile({ ...profile, size_band: e.target.value })}>
                {BANDS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select></div>
            {text('cx-countries', 'countries', 'Countries you operate in', 'For example Nigeria, Ghana')}
          </div>
          <div className="triple wide2">{text('cx-reg', 'regulations', 'Rules and regulators that apply',
            'For example CBN cybersecurity rules, NDPA, PCI DSS')}</div>
          <div className="triple wide2">{text('cx-crown', 'crown_jewels', 'What you cannot afford to lose',
            'The systems and data that would hurt most if they stopped or leaked')}</div>
          <div className="triple wide2">{text('cx-notes', 'notes', 'Other background', 'Anything else the AI should weigh')}</div>
          <ErrorText id="cx-form-e" text={errors.profile} />
          {canEdit && <button className="btn pri" type="submit">Save context</button>}
        </form>
      </Card>

      <div className="head"><div><h2>Assets</h2>
        <p className="mu">The systems and data your scenarios are about. Criticality, data held and exposure change how much risk the AI expects.</p></div>
        {canEdit && <button className="btn pri" onClick={() => { setEditing('new'); setAf(blankAsset); setErrors({}); }}>+ Add asset</button>}</div>
      <label className="radio"><input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} /> Show archived</label>
      <Card>
        {assets === null ? <p className="mu">Loading…</p> : assets.length === 0 ? (
          <p className="mu">No assets yet.{canEdit ? ' Add the first one with “Add asset”. AI suggestions work better with a list.' : ''}</p>
        ) : (
          <table>
            <thead><tr><th>Asset</th><th>Criticality</th><th>Data held</th><th>Exposure</th><th>Actions</th></tr></thead>
            <tbody>
              {assets.map((a) => (
                <tr key={a.id} className={a.archived ? 'dim' : ''}>
                  <td><b>{a.name}</b>{a.archived && <span className="pill tag"> Archived</span>}
                    {a.notes && <div className="mu small">{a.notes}</div>}</td>
                  <td>{label(CRITICALITY, a.criticality)}</td>
                  <td>{a.data_held || '—'}</td>
                  <td>{label(EXPOSURE, a.exposure ?? '')}</td>
                  <td className="actions">
                    {canEdit && <button className="btn" onClick={() => { setEditing(a.id); setAf(toAssetForm(a)); setErrors({}); }}
                      aria-label={`Edit ${a.name}`}>Edit</button>}
                    {canEdit && <button className="btn" onClick={() => archive(a, !a.archived)}
                      aria-label={`${a.archived ? 'Restore' : 'Archive'} ${a.name}`}>{a.archived ? 'Restore' : 'Archive'}</button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>

      {editing && canEdit && (
        <Card>
          <h2>{editing === 'new' ? 'Add an asset' : 'Edit asset'}</h2>
          <form onSubmit={saveAsset} aria-label="Asset form">
            <div className="triple wide2">
              <div><label htmlFor="as-name">Name</label>
                <input id="as-name" value={af.name} onChange={(e) => setAf({ ...af, name: e.target.value })} />
                <ErrorText id="as-name-e" text={errors.name} /></div>
              <div><label htmlFor="as-crit">Criticality</label>
                <select id="as-crit" value={af.criticality} onChange={(e) => setAf({ ...af, criticality: e.target.value })}>
                  {CRITICALITY.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                </select></div>
            </div>
            <div className="triple">
              <div><label htmlFor="as-data">Data held</label>
                <input id="as-data" value={af.data_held} onChange={(e) => setAf({ ...af, data_held: e.target.value })} />
                <div className="mu small">For example customer records, card data</div></div>
              <div><label htmlFor="as-exp">Exposure</label>
                <select id="as-exp" value={af.exposure} onChange={(e) => setAf({ ...af, exposure: e.target.value })}>
                  {EXPOSURE.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                </select></div>
              <div><label htmlFor="as-notes">Notes (optional)</label>
                <input id="as-notes" value={af.notes} onChange={(e) => setAf({ ...af, notes: e.target.value })} /></div>
            </div>
            <ErrorText id="as-form-e" text={errors.asset} />
            <p className="row"><button className="btn pri" type="submit">Save asset</button>
              <button type="button" className="btn" onClick={() => { setEditing(null); setErrors({}); }}>Cancel</button></p>
          </form>
        </Card>
      )}
    </>
  );
}
