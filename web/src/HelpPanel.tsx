import { useState } from 'react';

interface Props { onClose: () => void; onAgent: () => void; onSetup: () => void }

const GLOSSARY = [
  { term: 'FAIR', text: 'A way to put money and chance on a cyber risk. It uses how often an event happens and what it costs.' },
  { term: 'TEF', text: 'Threat event frequency: how many times a year an attempt or event could happen.' },
  { term: 'Vulnerability', text: 'The chance that an attempt succeeds. It is a share from 0 to 100%.' },
  { term: 'Primary loss', text: 'The direct cost when an event succeeds, for example fraud losses, response and downtime.' },
  { term: 'Secondary loss', text: 'The knock-on cost, for example fines, legal costs and lost customers.' },
  { term: 'Residual risk', text: 'The risk that is left after your controls do their work.' },
  { term: 'Inherent risk', text: 'The risk with no controls at all. It shows what protection is worth.' },
  { term: 'Risk appetite', text: 'The most loss the organisation is willing to expect in a year.' },
  { term: 'P90', text: 'A bad year: the loss that only 1 year in 10 goes above.' },
  { term: 'P95', text: 'A very bad year: the loss that only 1 year in 20 goes above.' },
  { term: 'Simulation', text: 'The app tries many possible years with your ranges, then counts the results. It does this locally; no AI is involved.' },
  { term: 'Origin', text: 'Where a value came from: you typed it, or you accepted an AI value. The AI never saves a value by itself.' },
  { term: 'Confidence', text: 'How strong the evidence behind an AI value is: high, medium or low. Low means you should find more data first.' },
];

const TOURS = [
  { title: 'Your first scenario', time: '4 min', text: 'Create a scenario, enter your ranges, link controls and run the numbers.' },
  { title: 'Accept an AI value safely', time: '3 min', text: 'Ask the AI, read the basis and the gap, then accept, edit or reject each factor.' },
  { title: 'Send a scenario for review', time: '3 min', text: 'Clear the health checks, submit the draft, and let a reviewer decide.' },
  { title: 'Import your workbook', time: '5 min', text: 'Open Setup & import, check what was found, then import in one step.' },
];

/** Screen 8: a slide-over help panel with search, plain-language glossary and guided tours. */
export default function HelpPanel({ onClose, onAgent, onSetup }: Props) {
  const [query, setQuery] = useState('');
  const q = query.trim().toLowerCase();
  const terms = GLOSSARY.filter((g) => !q || `${g.term} ${g.text}`.toLowerCase().includes(q));
  const tours = TOURS.filter((t) => !q || `${t.title} ${t.text}`.toLowerCase().includes(q));

  return (
    <aside className="help-panel" role="dialog" aria-label="Help and guides">
      <div className="head">
        <div><h2>Help &amp; guides</h2><p className="mu small">Plain words, short tours, and a way to ask the assistant.</p></div>
        <button className="link" onClick={onClose}>Close</button>
      </div>
      <label htmlFor="help-search">Search help</label>
      <input id="help-search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="For example: P90, appetite, import" />

      <div className="row wrap help-actions">
        <button className="btn pri" onClick={onAgent}>Ask the AI assistant</button>
        <button className="btn" onClick={onSetup}>Replay welcome wizard</button>
        <a className="btn" href="mailto:support@fairstudio.example?subject=FAIR%20Studio%20help">Contact support</a>
        <a className="btn" href="./template.xlsx" download>Download Excel template</a>
      </div>

      <h3>Guided tours</h3>
      {tours.length === 0 ? <p className="mu small">No tour matches “{query}”.</p> : (
        <ul className="help-list">
          {tours.map((t) => (
            <li key={t.title}><div className="row wrap"><b>{t.title}</b><span className="pill tag">{t.time}</span></div>
              <div className="mu small">{t.text}</div></li>
          ))}
        </ul>
      )}

      <h3>Plain-language glossary</h3>
      {terms.length === 0 ? <p className="mu small">No term matches “{query}”.</p> : (
        <dl className="glossary">
          {terms.map((g) => <div key={g.term}><dt>{g.term}</dt><dd>{g.text}</dd></div>)}
        </dl>
      )}
      <p className="mu small">Nothing here changes your data. The tours only open the page they describe.</p>
    </aside>
  );
}
