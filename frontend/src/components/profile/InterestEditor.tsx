import { useEffect, useState } from 'react';
import { Plus, Trash2 } from 'lucide-react';
import { apiClient } from '../../api/client';
import { sessionEpoch } from '../../stores/sessionState';

type Topic = { id: string; name: string; category: string };
type Selection = { id: string; interest: Topic; intensity_level: number };

async function catalog(signal: AbortSignal) {
  const topics: Topic[] = [];
  const limit = 200;
  for (;;) {
    const response = await apiClient.get('/interests/catalog', {
      signal, params: { limit, offset: topics.length },
    });
    const page: Topic[] = response.data.data;
    topics.push(...page);
    if (page.length < limit) return topics;
  }
}

function Level({ label, value, change }: {
  label: string; value: number; change: (level: number) => void;
}) {
  return (
    <select className="input-field" aria-label={label} value={value}
      onChange={event => change(Number(event.target.value))}>
      {Array.from({ length: 10 }, (_, i) => (
        <option key={i} value={i + 1}>{i + 1}/10</option>
      ))}
    </select>
  );
}

const row = { display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '0.75rem' } as const;

export function InterestEditor({ onScore }: { onScore: (score: number) => void }) {
  const [topics, setTopics] = useState<Topic[]>([]);
  const [saved, setSaved] = useState<Selection[]>([]);
  const [topic, setTopic] = useState('');
  const [level, setLevel] = useState(5);
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    Promise.all([catalog(signal), apiClient.get('/interests', { signal })])
      .then(([items, response]) => {
        if (signal.aborted) return;
        setTopics(items);
        setSaved(response.data.data);
      })
      .catch(() => {
        if (!signal.aborted) setError('Could not load your interests.');
      })
      .finally(() => { if (!signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [revision]);

  const available = topics.filter(item => !saved.some(s => s.interest.id === item.id));
  const categories = [...new Set(available.map(item => item.category))].sort();

  async function save(item?: Selection, next?: number) {
    if (busy || (!item && !topic)) return;
    const epoch = sessionEpoch();
    setBusy(true);
    setNotice('');
    try {
      if (!item) {
        const response = await apiClient.post('/interests', { interest_id: topic, intensity_level: level });
        setSaved(current => [...current, response.data.data]);
        setTopic('');
        setLevel(5);
        setNotice('Interest added.');
      } else if (next !== undefined) {
        const response = await apiClient.patch('/interests/' + item.id, { intensity_level: next });
        setSaved(current => current.map(s => s.id === item.id ? response.data.data : s));
        setNotice('Interest level updated.');
        return;
      } else {
        await apiClient.delete('/interests/' + item.id);
        setSaved(current => current.filter(s => s.id !== item.id));
        setNotice('Interest removed.');
      }
      // Replacing the profile object would reset unsaved fields in the parent form.
      if (sessionEpoch() === epoch) {
        try {
          const response = await apiClient.get('/profiles');
          if (sessionEpoch() === epoch) onScore(response.data.data.twin_completeness_score);
        } catch {
          setNotice('Interest saved. Reload to refresh profile completeness.');
        }
      }
    } catch {
      setError('Could not confirm the change. Refresh interests to check what was saved.');
    } finally {
      setBusy(false);
    }
  }

  if (loading) return <p role="status">Loading interests…</p>;
  if (error) return (
    <div style={row}>
      <span role="alert">{error}</span>
      <button type="button" className="btn btn-secondary" onClick={() => {
        setLoading(true);
        setError('');
        setTopic('');
        setRevision(r => r + 1);
      }}>Refresh interests</button>
    </div>
  );

  return (
    <fieldset disabled={busy} aria-label="Domain interests" aria-busy={busy}
      style={{ border: 0, margin: 0, padding: 0, minWidth: 0 }}>
      <p style={{ color: 'var(--text-secondary)', margin: '0 0 1rem', fontSize: '0.875rem' }}>
        Rate your interest from 1 (curious) to 10 (very interested). Changes save automatically.
      </p>
      {available.length ? (
        <div style={row}>
          <select className="input-field" aria-label="Choose an interest" value={topic}
            style={{ flex: '1 1 14rem', minWidth: 0, maxWidth: '100%' }}
            onChange={event => setTopic(event.target.value)}>
            <option value="">Choose an interest</option>
            {categories.map(category => (
              <optgroup key={category} label={category.charAt(0).toUpperCase() + category.slice(1)}>
                {available.filter(t => t.category === category).map(t => (
                  <option key={t.id} value={t.id}>{t.name}</option>
                ))}
              </optgroup>
            ))}
          </select>
          <Level label="New interest level" value={level} change={setLevel} />
          <button type="button" className="btn btn-primary" disabled={!topic} onClick={() => save()}>
            <Plus size={16} /> Add interest
          </button>
        </div>
      ) : <p>{topics.length ? 'All interests added.' : 'No interests available.'}</p>}
      <div role="status" style={{ fontSize: '0.875rem', marginTop: '0.75rem' }}>
        {busy ? 'Saving…' : notice}
      </div>
      {saved.map(item => (
        <div key={item.id} style={{ ...row, borderTop: '1px solid var(--bg-elevated)', padding: '0.75rem 0' }}>
          <strong style={{ flex: '1 1 10rem', overflowWrap: 'anywhere' }}>{item.interest.name}</strong>
          <Level label={'Interest level for ' + item.interest.name} value={item.intensity_level}
            change={value => save(item, value)} />
          <button type="button" className="btn btn-secondary" aria-label={'Remove interest ' + item.interest.name}
            onClick={() => save(item)}><Trash2 size={16} /> Remove</button>
        </div>
      ))}
    </fieldset>
  );
}
