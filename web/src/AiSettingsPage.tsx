import { FormEvent, useEffect, useState } from 'react';
import { ApiError, AuthError, getAiSettings, putAiSettings } from './api';
import type { AiStatus } from './api';
import { Card } from './components';

interface Props { onSessionEnded: () => void }

const PROVIDER_LABEL: Record<string, string> = {
  '': 'Not set (AI is off)',
  openai: 'OpenAI',
  'azure-openai': 'Azure OpenAI',
  anthropic: 'Anthropic',
  openrouter: 'OpenRouter',
  ollama: 'Ollama (on your own computer)',
  local: 'A local model server',
};

const SEARCH_LABEL: Record<string, string> = {
  tavily: 'Tavily',
  bing: 'Bing (Azure AI Search)',
  duckduckgo: 'DuckDuckGo (no key needed)',
  none: 'None (switch research off)',
};

/** Admin page: choose the model and the web search. The keys are never sent back to the browser. */
export default function AiSettingsPage({ onSessionEnded }: Props) {
  const [status, setStatus] = useState<AiStatus | null>(null);
  const [f, setF] = useState({ provider: '', name: '', url: '', search: 'tavily' });
  const [searchProviders, setSearchProviders] = useState<string[]>([]);
  const [modelKey, setModelKey] = useState('');
  const [searchKey, setSearchKey] = useState('');
  const [dropModelKey, setDropModelKey] = useState(false);
  const [dropSearchKey, setDropSearchKey] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  function fill(s: AiStatus) {
    setStatus(s);
    setF({ provider: s.model.provider, name: s.model.model, url: s.model.base_url, search: s.search.provider || 'tavily' });
    setModelKey(''); setSearchKey(''); setDropModelKey(false); setDropSearchKey(false);
  }
  useEffect(() => {
    getAiSettings().then((s) => {
      setSearchProviders(s.search_providers || []);
      fill(s);
    }).catch((e) => {
      if (e instanceof AuthError) onSessionEnded(); else setError(e instanceof ApiError ? e.message : 'Something went wrong.');
    });
  }, [onSessionEnded]);

  async function submit(e: FormEvent) {
    e.preventDefault(); setError(''); setMessage(''); setBusy(true);
    try {
      const out = await putAiSettings({
        model_provider: f.provider, model_name: f.name, model_base_url: f.url,
        model_api_key: dropModelKey ? '' : (modelKey.trim() ? modelKey.trim() : null),
        search_provider: f.search,
        tavily_api_key: dropSearchKey ? '' : (searchKey.trim() ? searchKey.trim() : null),
      });
      fill(out);
      setMessage('Settings saved. They apply at once. You do not need to restart the app.');
    } catch (err) {
      if (err instanceof AuthError) onSessionEnded();
      else setError(err instanceof ApiError ? err.message : 'Something went wrong. Please try again.');
    } finally { setBusy(false); }
  }

  const keyField = (id: string, label: string, saved: boolean, value: string, set: (v: string) => void,
                    drop: boolean, setDrop: (v: boolean) => void, help: string) => (
    <div>
      <label htmlFor={id}>{label}</label>
      <input id={id} type="password" autoComplete="off" value={value} disabled={drop}
        placeholder={saved ? 'Saved. Type a new key to replace it.' : 'Not set.'}
        onChange={(e) => set(e.target.value)} />
      <div className="mu small">{help}</div>
      {saved && <label className="radio"><input type="checkbox" checked={drop} onChange={(e) => setDrop(e.target.checked)} /> Remove the saved key</label>}
    </div>
  );

  const state = (label: string, ready: boolean, missing: string[]) => (
    <p>
      <b>{label}:</b> {ready ? 'ready' : 'not ready'}
      {!ready && missing.length > 0 && <span className="mu"> — still needed: {missing.join(', ')}</span>}
    </p>
  );

  return (
    <>
      <h1>AI settings</h1>
      <p className="mu">Choose the model and the web search that the AI features use. Only admins can change these.</p>

      {status && <Card>
        <h2>What is set now</h2>
        {state('Model', status.model.ready, status.model.missing)}
        {state('Web search', status.search.ready, status.search.missing)}
        <p className="mu small">
          Values saved on this page are kept in <code>{status.settings_file}</code> and they replace the values in <code>.env</code>.
          Keys are never sent back to the browser. {status.saved_on_page ? 'This page has saved values.' : 'No values are saved from this page yet.'}
        </p>
      </Card>}

      {error && <div role="alert" className="err block">{error}</div>}
      {message && <div role="status" className="note">{message}</div>}

      {!status ? <p className="mu">Loading…</p> : (
        <form onSubmit={submit} aria-label="AI settings">
          <Card>
            <h2>The model</h2>
            <div>
              <label htmlFor="ai-prov">Provider</label>
              <select id="ai-prov" value={f.provider} onChange={(e) => setF({ ...f, provider: e.target.value })}>
                {Object.keys(PROVIDER_LABEL).map((p) => <option key={p} value={p}>{PROVIDER_LABEL[p]}</option>)}
              </select>
            </div>
            <div>
              <label htmlFor="ai-name">Model name</label>
              <input id="ai-name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="for example gpt-4.1-mini" />
              <div className="mu small">Use the exact name your provider gives. Leave empty while AI is off.</div>
            </div>
            <div>
              <label htmlFor="ai-url">Base URL (only if your provider needs one)</label>
              <input id="ai-url" value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} placeholder="for example http://127.0.0.1:11434/v1" />
            </div>
            {keyField('ai-key', 'Model API key', status.model.api_key_set, modelKey, setModelKey, dropModelKey, setDropModelKey,
              'Not needed for Ollama. The key is stored on the server and is not shown again.')}
          </Card>
          <Card>
            <h2>The web search for citations</h2>
            <div>
              <label htmlFor="ai-search">Provider</label>
              <select id="ai-search" value={f.search} onChange={(e) => setF({ ...f, search: e.target.value })}>
                {searchProviders.length ? searchProviders.map((p) => (
                  <option key={p} value={p}>{SEARCH_LABEL[p] ?? p}</option>
                )) : Object.keys(SEARCH_LABEL).map((p) => (
                  <option key={p} value={p}>{SEARCH_LABEL[p] ?? p}</option>
                ))}
              </select>
            </div>
            {f.search === 'tavily' && keyField('ai-tav', 'Tavily API key', status.search.api_key_set, searchKey, setSearchKey,
              dropSearchKey, setDropSearchKey, 'Get a key at tavily.com. Research shows sources only when this key is set.')}
            {f.search === 'duckduckgo' && <p className="mu small">DuckDuckGo needs no key. The research tools run on the server, so the server must reach duckduckgo.com.</p>}
            {f.search === 'bing' && <p className="mu small">Bing needs an Azure API key. Set <code>BING_SEARCH_API_KEY</code> in the server <code>.env</code> file, then restart the API container.</p>}
            {f.search === 'none' && <p className="mu small">Web research is off. No API key is needed.</p>}
          </Card>
          <button className="btn pri" type="submit" disabled={busy}>{busy ? 'Saving…' : 'Save AI settings'}</button>
        </form>
      )}
    </>
  );
}
