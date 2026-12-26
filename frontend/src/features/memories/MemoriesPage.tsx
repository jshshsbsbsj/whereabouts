import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { getSystemInfo, listScenes, sceneThumbnailUrl, searchScenes } from '../../lib/api';
import type { SceneSummary, SearchItem } from '../../lib/types';
import './memories.css';

const PAGE_SIZE = 24;
const EXAMPLES = ['keys', 'backpack', 'cup', 'chair', 'laptop', 'book', 'bottle', 'cell phone'];

interface CardItem {
  scene: SceneSummary;
  detectionId: string | null;
  matchReason: string | null;
  detectionLabel: string | null;
  confidence: number | null;
}

function fmtDate(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
}
function dayLabel(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? 'Saved scenes' : d.toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
}
function errText(e: unknown): string {
  return e instanceof Error ? e.message : 'Something went wrong loading your memories.';
}

export default function MemoriesPage() {
  const [params, setParams] = useSearchParams();
  const initialQ = params.get('q') ?? '';
  const [input, setInput] = useState(initialQ);
  const [query, setQuery] = useState(initialQ);
  const [tag, setTag] = useState(params.get('tag') ?? '');
  const [minConfidence, setMinConfidence] = useState(0);
  const [items, setItems] = useState<CardItem[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [supported, setSupported] = useState<boolean | null>(null);
  const [resolved, setResolved] = useState<string | null>(null);
  const [categories, setCategories] = useState<string[]>([]);
  const requestRef = useRef(0);

  // Keep input in sync when arriving via ?q= (e.g. from Overview search).
  useEffect(() => {
    const q = params.get('q') ?? '';
    setInput(q);
    setQuery(q);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params.get('q')]);

  // Debounce typing, then reflect in the URL so searches are shareable/back-safe.
  useEffect(() => {
    const t = window.setTimeout(() => {
      setQuery(input.trim());
      setParams((prev) => {
        const next = new URLSearchParams(prev);
        if (input.trim()) next.set('q', input.trim()); else next.delete('q');
        return next;
      }, { replace: true });
    }, 350);
    return () => window.clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [input]);

  useEffect(() => {
    let alive = true;
    getSystemInfo()
      .then((info) => { if (alive) setCategories(info.categories ?? []); })
      .catch(() => { /* hints are optional */ });
    return () => { alive = false; };
  }, []);

  const searching = query.length > 0 || minConfidence > 0;

  const load = useCallback(async (nextOffset: number, append: boolean) => {
    const req = ++requestRef.current;
    if (append) setLoadingMore(true); else setLoading(true);
    setError(null);
    try {
      let cards: CardItem[];
      let count: number;
      if (searching) {
        const res = await searchScenes({ q: query, limit: PAGE_SIZE, offset: nextOffset, min_confidence: minConfidence || undefined, tag: tag.trim() || undefined });
        if (req !== requestRef.current) return;
        setSupported(res.supported);
        setResolved(res.resolved_category);
        count = res.total;
        cards = res.items.map((it: SearchItem) => ({
          scene: it.scene,
          detectionId: it.detection?.id ?? null,
          matchReason: it.match_reason,
          detectionLabel: it.detection ? (it.detection.display_label || it.detection.class_label) : null,
          confidence: it.detection?.confidence ?? null,
        }));
      } else {
        const res = await listScenes({ limit: PAGE_SIZE, offset: nextOffset, tag: tag.trim() || undefined, sort: 'recent' });
        if (req !== requestRef.current) return;
        setSupported(null);
        setResolved(null);
        count = res.total;
        cards = res.items.map((scene) => ({ scene, detectionId: null, matchReason: null, detectionLabel: null, confidence: null }));
      }
      setTotal(count);
      setOffset(nextOffset);
      setItems((prev) => (append ? [...prev, ...cards] : cards));
    } catch (e) {
      if (req === requestRef.current) setError(errText(e));
    } finally {
      if (req === requestRef.current) { setLoading(false); setLoadingMore(false); }
    }
  }, [searching, query, minConfidence, tag]);

  useEffect(() => { void load(0, false); }, [load]);

  const suggestions = useMemo(() => {
    const pool = categories.length ? categories : EXAMPLES;
    if (!query) return EXAMPLES.filter((c) => !categories.length || categories.includes(c)).slice(0, 8);
    const q = query.toLowerCase();
    return pool.filter((c) => c.toLowerCase().includes(q)).slice(0, 8);
  }, [categories, query]);

  const groups = useMemo(() => {
    const map = new Map<string, CardItem[]>();
    for (const item of items) {
      const key = dayLabel(item.scene.captured_at || item.scene.created_at);
      map.set(key, [...(map.get(key) ?? []), item]);
    }
    return [...map.entries()];
  }, [items]);

  const hasMore = items.length < total;

  return (
    <main className="wa-memories">
      <h1>Memories</h1>
      <p className="wa-memories__lede">
        Search your saved scenes by what was detected in them. Results show where a category was
        last detected in a saved scene — a detection is an observation in that photo, not proof
        about a specific physical item.
      </p>

      <form className="wa-memories__search" role="search" onSubmit={(e) => e.preventDefault()}>
        <div className="wa-memories__field">
          <label htmlFor="wa-mem-q">Search detected categories, titles, notes and tags</label>
          <input id="wa-mem-q" type="search" value={input} onChange={(e) => setInput(e.target.value)}
            placeholder="Try “backpack”, “cup” or “keys”" autoComplete="off" />
        </div>
        <div className="wa-memories__field wa-memories__field--narrow">
          <label htmlFor="wa-mem-tag">Tag</label>
          <input id="wa-mem-tag" type="text" value={tag} onChange={(e) => setTag(e.target.value)} placeholder="Any tag" autoComplete="off" />
        </div>
        <div className="wa-memories__field wa-memories__field--narrow">
          <label htmlFor="wa-mem-conf">Minimum confidence</label>
          <select id="wa-mem-conf" value={minConfidence} onChange={(e) => setMinConfidence(Number(e.target.value))}>
            <option value={0}>Any confidence</option>
            <option value={0.35}>At least 35%</option>
            <option value={0.5}>At least 50%</option>
            <option value={0.7}>At least 70%</option>
            <option value={0.9}>At least 90%</option>
          </select>
        </div>
      </form>

      <div className="wa-memories__hints" aria-label="Supported category suggestions">
        <span>{query ? 'Supported categories matching your search:' : 'The local model can detect categories like:'}</span>
        {suggestions.map((c) => (
          <button key={c} type="button" className="wa-memories__chip" onClick={() => setInput(c)}>{c}</button>
        ))}
        {categories.length > 0 && <span>({categories.length} categories supported)</span>}
      </div>

      {supported === false && query && (
        <div className="wa-memories__notice" role="status">
          <strong>“{query}” is not one of the supported detection categories.</strong>{' '}
          We still searched scene titles, notes and tags. Try a supported category above — for
          example, small personal items may only be detected under a broader category.
        </div>
      )}
      {resolved && query && supported !== false && (
        <p className="wa-memories__meta" role="status">Showing scenes where <strong>{resolved}</strong> was detected, plus title, note and tag matches.</p>
      )}

      <p className="wa-memories__meta" aria-live="polite">
        {loading ? 'Loading scenes…' : error ? '' : `${total} ${total === 1 ? 'scene' : 'scenes'}${searching ? ' matching' : ' saved'}`}
      </p>

      {error && (
        <div className="wa-memories__empty" role="alert">
          <h2>Couldn’t load memories</h2>
          <p>{error}</p>
          <button type="button" className="wa-memories__btn" onClick={() => void load(0, false)}>Try again</button>
        </div>
      )}

      {loading && !error && (
        <div className="wa-memories__grid" aria-hidden="true">
          {[0, 1, 2, 3].map((i) => <div key={i} className="wa-memories__skeleton" />)}
        </div>
      )}

      {!loading && !error && items.length === 0 && (
        <div className="wa-memories__empty">
          <h2>{searching || tag ? 'No matching scenes' : 'No memories yet'}</h2>
          <p>{searching || tag
            ? 'Nothing saved matches that search yet. Try a supported category, lower the confidence filter, or clear the tag.'
            : 'Capture or import a photo of a space and it will appear here once detection finishes.'}</p>
          {searching || tag ? (
            <button type="button" className="wa-memories__btn wa-memories__btn--ghost"
              onClick={() => { setInput(''); setTag(''); setMinConfidence(0); }}>Clear search and filters</button>
          ) : (
            <Link className="wa-memories__btn" to="/capture">Capture your first scene</Link>
          )}
        </div>
      )}

      {!loading && !error && groups.map(([day, dayItems]) => (
        <section key={day} aria-label={`Scenes from ${day}`}>
          <h2 className="wa-memories__day">{day}</h2>
          <div className="wa-memories__grid">
            {dayItems.map(({ scene, detectionId, matchReason, detectionLabel, confidence }) => (
              <Link key={`${scene.id}-${detectionId ?? 'scene'}`} className="wa-memories__card"
                to={`/memories/${encodeURIComponent(scene.id)}${detectionId ? `?detection=${encodeURIComponent(detectionId)}` : ''}`}>
                <img className="wa-memories__thumb" src={sceneThumbnailUrl(scene.id)}
                  alt={`Thumbnail of ${scene.title || 'saved scene'}`} loading="lazy" />
                <span className="wa-memories__body">
                  <span className="wa-memories__title">{scene.title || 'Untitled scene'}</span>
                  <span className="wa-memories__sub">
                    {fmtDate(scene.captured_at || scene.created_at)} · {scene.status}
                    {scene.detection_count != null ? ` · ${scene.detection_count} detection${scene.detection_count === 1 ? '' : 's'}` : ''}
                  </span>
                  {scene.top_labels?.length > 0 && <span className="wa-memories__sub">Detected: {scene.top_labels.join(', ')}</span>}
                  {matchReason && <span className="wa-memories__reason">{matchReason}</span>}
                  {detectionLabel && (
                    <span className="wa-memories__sub">
                      {detectionLabel} last detected in a saved scene
                      {confidence != null ? ` · ${Math.round(confidence * 100)}% confidence` : ''}
                    </span>
                  )}
                  {scene.tags?.length > 0 && (
                    <span className="wa-memories__tags">{scene.tags.map((t) => <span key={t} className="wa-memories__tag">{t}</span>)}</span>
                  )}
                </span>
              </Link>
            ))}
          </div>
        </section>
      ))}

      {hasMore && !loading && !error && (
        <div className="wa-memories__more">
          <button type="button" className="wa-memories__btn wa-memories__btn--ghost" disabled={loadingMore}
            onClick={() => void load(offset + PAGE_SIZE, true)}>
            {loadingMore ? 'Loading more…' : `Load more (${items.length} of ${total})`}
          </button>
        </div>
      )}
    </main>
  );
}
