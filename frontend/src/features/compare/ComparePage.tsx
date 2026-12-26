import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ArrowLeftRight, Equal, MinusCircle, PlusCircle, TrendingDown, TrendingUp } from 'lucide-react';
import { compareScenes, listScenes, sceneThumbnailUrl } from '../../lib/api';
import type { CompareResult, CompareRow, SceneSummary } from '../../lib/types';
import './compare.css';

const STATE_META: Record<CompareRow['state'], { text: string; Icon: typeof PlusCircle }> = {
  appeared: { text: 'Detected in B, not in A', Icon: PlusCircle },
  not_detected_in_b: { text: 'Not detected in B', Icon: MinusCircle },
  increased: { text: 'More detected in B', Icon: TrendingUp },
  decreased: { text: 'Fewer detected in B', Icon: TrendingDown },
  unchanged: { text: 'Same count detected', Icon: Equal },
};

function fmtDate(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
}
const pct = (v: number | null | undefined) => (v == null ? '—' : `${Math.round(v * 100)}%`);

export default function ComparePage() {
  const [params, setParams] = useSearchParams();
  const [scenes, setScenes] = useState<SceneSummary[]>([]);
  const [aId, setAId] = useState(params.get('a') ?? '');
  const [bId, setBId] = useState(params.get('b') ?? '');
  const [result, setResult] = useState<CompareResult | null>(null);
  const [loadingScenes, setLoadingScenes] = useState(true);
  const [comparing, setComparing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    listScenes({ limit: 100, offset: 0, sort: 'recent' })
      .then((res) => {
        if (!alive) return;
        setScenes(res.items);
        setAId((prev) => prev || res.items[1]?.id || res.items[0]?.id || '');
        setBId((prev) => prev || res.items[0]?.id || '');
      })
      .catch((e) => { if (alive) setError(e instanceof Error ? e.message : 'Could not load scenes.'); })
      .finally(() => { if (alive) setLoadingScenes(false); });
    return () => { alive = false; };
  }, []);

  const sceneA = scenes.find((s) => s.id === aId);
  const sceneB = scenes.find((s) => s.id === bId);
  const sameScene = Boolean(aId && aId === bId);

  async function compare() {
    if (!aId || !bId || sameScene) return;
    setComparing(true); setError(null);
    try {
      const res = await compareScenes(aId, bId);
      setResult(res);
      setParams({ a: aId, b: bId }, { replace: true });
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Comparison failed.');
    } finally { setComparing(false); }
  }

  const picker = (side: 'A' | 'B', value: string, setValue: (v: string) => void, scene?: SceneSummary) => (
    <div className="wa-compare__picker">
      <label htmlFor={`wa-compare-${side}`}>Scene {side}{side === 'A' ? ' (earlier)' : ' (later)'}</label>
      <select id={`wa-compare-${side}`} value={value} onChange={(e) => { setValue(e.target.value); setResult(null); }} disabled={loadingScenes}>
        <option value="">Choose a scene…</option>
        {scenes.map((s) => (
          <option key={s.id} value={s.id}>
            {(s.title || 'Untitled scene')} — {fmtDate(s.captured_at || s.created_at)} ({s.detection_count} detections)
          </option>
        ))}
      </select>
      {scene && (
        <>
          <img className="wa-compare__thumb" src={sceneThumbnailUrl(scene.id)}
            alt={`Thumbnail of scene ${side}: ${scene.title || 'Untitled scene'}`} />
          <p className="wa-compare__sub">
            {fmtDate(scene.captured_at || scene.created_at)} · {scene.status}
            {scene.top_labels?.length ? ` · Detected: ${scene.top_labels.join(', ')}` : ''}
          </p>
          <p className="wa-compare__sub"><Link to={`/memories/${encodeURIComponent(scene.id)}`}>Open scene {side}</Link></p>
        </>
      )}
    </div>
  );

  return (
    <main className="wa-compare">
      <h1>Compare scenes</h1>
      <p className="wa-compare__lede">
        Compare what categories were detected in two saved scenes — for example the same desk
        before and after. This is a category-level comparison of two photos.
      </p>

      <div className="wa-compare__caveat" role="note">
        <strong>Please read results carefully:</strong> “not detected” does not mean an item is
        gone, and matching categories do not prove it is the same physical item. Detection can
        miss small, hidden or occluded things, and counts are detections in each photo — not an
        inventory.
      </div>

      {error && <div className="wa-compare__caveat wa-compare__error" role="alert">{error}</div>}

      {!loadingScenes && scenes.length < 2 ? (
        <div className="wa-compare__empty">
          <h2>You need at least two saved scenes to compare</h2>
          <p>Capture the same space at two different times, then come back here.</p>
          <Link className="wa-compare__btn" to="/capture">Capture a scene</Link>
        </div>
      ) : (
        <>
          <div className="wa-compare__pickers">
            {picker('A', aId, setAId, sceneA)}
            <button type="button" className="wa-compare__btn wa-compare__btn--ghost wa-compare__swap"
              aria-label="Swap scene A and scene B"
              onClick={() => { setAId(bId); setBId(aId); setResult(null); }}>
              <ArrowLeftRight size={18} aria-hidden="true" /> Swap
            </button>
            {picker('B', bId, setBId, sceneB)}
          </div>

          {sameScene && <p className="wa-compare__caveat" role="status">Scene A and scene B are the same scene. Choose two different scenes to compare.</p>}

          <div className="wa-compare__actions">
            <button type="button" className="wa-compare__btn" disabled={!aId || !bId || sameScene || comparing} onClick={() => void compare()}>
              {comparing ? 'Comparing…' : 'Compare detections'}
            </button>
          </div>
        </>
      )}

      {result && (
        <section aria-label="Comparison results">
          <h2>Results</h2>
          {result.summary && <p>{result.summary}</p>}
          <div className="wa-compare__caveat" role="note">{result.caveat || 'Category-level comparison only: not detected does not mean gone, and the same category does not prove the same physical item.'}</div>
          {result.rows.length === 0 ? (
            <div className="wa-compare__empty">
              <h3>No detections to compare</h3>
              <p>Neither scene has detections yet. Check both scenes finished processing, then try again.</p>
            </div>
          ) : (
            <div className="wa-compare__table-wrap">
              <table>
                <caption className="wa-compare__sub" style={{ textAlign: 'left', padding: '12px 14px' }}>
                  Detected category counts in scene A versus scene B
                </caption>
                <thead>
                  <tr><th scope="col">Category</th><th scope="col">In A</th><th scope="col">In B</th><th scope="col">Change</th><th scope="col">What changed</th><th scope="col">Avg confidence A / B</th></tr>
                </thead>
                <tbody>
                  {result.rows.map((row) => {
                    const meta = STATE_META[row.state] ?? STATE_META.unchanged;
                    const Icon = meta.Icon;
                    return (
                      <tr key={row.label}>
                        <th scope="row">{row.label}</th>
                        <td>{row.count_a}</td>
                        <td>{row.count_b}</td>
                        <td>{row.delta > 0 ? `+${row.delta}` : row.delta}</td>
                        <td><span className="wa-compare__state"><Icon size={18} aria-hidden="true" />{meta.text}</span></td>
                        <td>{pct(row.avg_confidence_a)} / {pct(row.avg_confidence_b)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </main>
  );
}
