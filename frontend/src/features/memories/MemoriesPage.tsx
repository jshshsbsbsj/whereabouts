import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { getSystemInfo, listScenes, sceneThumbnailUrl, searchScenes } from '../../lib/api';
import type { MatchKind, SceneSummary, SearchItem } from '../../lib/types';
import { MATCH_KIND_EXPLAINER, matchKindClass, matchKindLabel, matchScoreLabel } from '../search/matchKind';
import { formatTimestampMs } from '../video/videoHelpers';
import { MapPin, Search } from 'lucide-react';
import Logo from '../../components/Logo';
import './memories.css';

const PAGE_SIZE = 24;
const EXAMPLES = ['blue notebook', 'my backpack', 'cat on the sofa', 'keys by the door', 'red mug', 'laptop on the desk'];
const CATEGORY_EXAMPLES = ['keys', 'backpack', 'cup', 'chair', 'laptop', 'book', 'bottle', 'cell phone'];

interface CardItem {
  scene: SceneSummary;
  detectionId: string | null;
  matchReason: string | null;
  detectionLabel: string | null;
  confidence: number | null;
  matchKind: MatchKind | null;
  score: number | null;
  timestampMs: number | null;
  /** Normalized detection box, for the hand-circled evidence overlay. */
  box: { x1: number; y1: number; x2: number; y2: number } | null;
}

function detailHref(item: CardItem): string {
  const params = new URLSearchParams();
  if (item.detectionId) params.set('detection', item.detectionId);
  if (item.timestampMs != null) params.set('t', String(Math.round(item.timestampMs)));
  const qs = params.toString();
  return `/memories/${encodeURIComponent(item.scene.id)}${qs ? `?${qs}` : ''}`;
}

function fmtDate(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
}
function dayLabel(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return 'Saved scenes';
  const today = new Date();
  const yesterday = new Date(today);
  yesterday.setDate(today.getDate() - 1);
  if (d.toDateString() === today.toDateString()) return 'Today';
  if (d.toDateString() === yesterday.toDateString()) return 'Yesterday';
  return d.toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
}
function errText(e: unknown): string {
  return e instanceof Error ? e.message : 'Something went wrong loading your memories.';
}

/** Hand-drawn red ellipse circling the matched object, thread stitching in. */
function EvidenceCircle({ box, label }: { box: NonNullable<CardItem['box']>; label: string | null }) {
  const cx = ((box.x1 + box.x2) / 2) * 100;
  const cy = ((box.y1 + box.y2) / 2) * 100;
  const rx = Math.max(9, ((box.x2 - box.x1) / 2) * 100 + 4);
  const ry = Math.max(12, ((box.y2 - box.y1) / 2) * 100 + 5);
  return (
    <svg className="wa-memories__evidence" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
      <path
        className="wa-memories__evidence-thread"
        d={`M -2 6 C ${cx * 0.4} 2, ${cx * 0.75} ${Math.max(2, cy - ry - 8)}, ${cx} ${cy - ry}`}
        pathLength={100}
      />
      <ellipse
        className="wa-memories__evidence-ring"
        cx={cx}
        cy={cy}
        rx={rx}
        ry={ry}
        pathLength={100}
        transform={`rotate(-4 ${cx} ${cy})`}
      />
      <ellipse
        className="wa-memories__evidence-ring wa-memories__evidence-ring--echo"
        cx={cx + 1.2}
        cy={cy + 1.6}
        rx={rx * 1.04}
        ry={ry * 1.03}
        pathLength={100}
        transform={`rotate(-2 ${cx} ${cy})`}
      />
      {label ? (
        <text className="wa-memories__evidence-label" x={Math.min(96, cx + rx * 0.55)} y={Math.max(7, cy - ry - 2)}>
          {label}
        </text>
      ) : null}
    </svg>
  );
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
          matchKind: it.match_kind ?? null,
          score: it.score ?? null,
          timestampMs: it.timestamp_ms ?? it.detection?.frame_timestamp_ms ?? null,
          box: it.detection
            ? { x1: it.detection.x1, y1: it.detection.y1, x2: it.detection.x2, y2: it.detection.y2 }
            : null,
        }));
      } else {
        const res = await listScenes({ limit: PAGE_SIZE, offset: nextOffset, tag: tag.trim() || undefined, sort: 'recent' });
        if (req !== requestRef.current) return;
        setSupported(null);
        setResolved(null);
        count = res.total;
        cards = res.items.map((scene) => ({ scene, detectionId: null, matchReason: null, detectionLabel: null, confidence: null, matchKind: null, score: null, timestampMs: null, box: null }));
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
    const pool = categories.length ? categories : CATEGORY_EXAMPLES;
    if (!query) return CATEGORY_EXAMPLES.filter((c) => !categories.length || categories.includes(c)).slice(0, 8);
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
      <header className="wa-memories__masthead">
        <Logo variant="lockup" size={44} animated />
        <p className="wa-memories__chapter" aria-hidden="true">
          <span className="wa-memories__chapter-no">03</span> Memory Timeline
        </p>
      </header>

      <section className="wa-memories__hero">
        <h1>Memory <em>timeline</em></h1>
        <p className="wa-memories__lede">
          Everything, in order. Ask in your own words — “blue notebook”, “cat on the sofa” — or
          search a category like “backpack”. Results show where something was last detected in a
          saved scene or video; a detection is an observation in that saved media, not proof
          about a specific physical item.
        </p>
        <p className="wa-memories__hand-note" aria-hidden="true">follow the red thread ↴</p>

        <form className="wa-memories__search" role="search" onSubmit={(e) => e.preventDefault()}>
          <div className="wa-memories__field wa-memories__field--grow">
            <label htmlFor="wa-mem-q">Search in your own words, or by category, title, note and tag</label>
            <span className="wa-memories__inputwrap">
              <Search size={19} aria-hidden="true" />
              <input id="wa-mem-q" type="search" value={input} onChange={(e) => setInput(e.target.value)}
                placeholder="Try “blue notebook”, “backpack” or “cat on the sofa”" autoComplete="off" />
              <span className="wa-memories__pinbtn" aria-hidden="true"><MapPin size={18} /></span>
            </span>
          </div>
          <div className="wa-memories__field">
            <label htmlFor="wa-mem-tag">Tag</label>
            <input id="wa-mem-tag" type="text" value={tag} onChange={(e) => setTag(e.target.value)} placeholder="Any tag" autoComplete="off" />
          </div>
          <div className="wa-memories__field">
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
      </section>

      <div className="wa-memories__hints" aria-label="Search examples">
        <span className="wa-memories__hints-label">Try:</span>
        {EXAMPLES.map((example, i) => (
          <button key={example} type="button" className="wa-memories__chip"
            style={{ ['--tilt' as string]: `${[-2, 1.5, -1, 2, -1.5, 1][i % 6]}deg`, animationDelay: `${i * 0.05}s` }}
            onClick={() => setInput(example)}>{example}</button>
        ))}
      </div>
      <div className="wa-memories__hints" aria-label="Supported category suggestions">
        <span className="wa-memories__hints-label">{query ? 'Supported categories matching your search:' : 'The local detector recognises categories like:'}</span>
        {suggestions.map((c, i) => (
          <button key={c} type="button" className="wa-memories__chip wa-memories__chip--cat"
            style={{ ['--tilt' as string]: `${[1.2, -1.4, 0.8, -0.9][i % 4]}deg`, animationDelay: `${i * 0.04}s` }}
            onClick={() => setInput(c)}>{c}</button>
        ))}
        {categories.length > 0 && <span className="wa-memories__hints-count">({categories.length} categories supported)</span>}
      </div>
      {searching && <p className="wa-memories__explainer">{MATCH_KIND_EXPLAINER}</p>}

      {supported === false && query && (
        <div className="wa-memories__notice" role="status">
          <strong>“{query}” is not one of the supported detection categories.</strong>{' '}
          {items.length > 0
            ? 'The matches below come from free-text similarity and from scene titles, notes and tags — check each match reason for how it matched. Similarity is not identity: a similar-looking item is not proof it is the same physical item.'
            : 'We still searched scene titles, notes and tags, and free-text similarity when the semantic model is installed and enabled. Try a supported category above, or describe the item differently — small personal items may only be detected under a broader category.'}
        </div>
      )}
      {resolved && query && supported !== false && (
        <p className="wa-memories__meta" role="status">Showing scenes where <strong>{resolved}</strong> was detected, plus title, note and tag matches.</p>
      )}

      <p className="wa-memories__meta" aria-live="polite">
        {loading ? 'Loading scenes…' : error ? '' : `${total} ${total === 1 ? 'scene' : 'scenes'}${searching ? ' matching' : ' saved'} — pinned along the thread, newest first.`}
      </p>

      {error && (
        <div className="wa-memories__empty" role="alert">
          <div className="wa-memories__empty-logo"><Logo variant="mark" size={64} animated /></div>
          <h2>Couldn’t load memories</h2>
          <p className="wa-memories__empty-hand">the thread snapped — let’s tie it again</p>
          <p>{error}</p>
          <button type="button" className="wa-memories__btn" onClick={() => void load(0, false)}>Try again</button>
        </div>
      )}

      {loading && !error && (
        <div className="wa-memories__timeline" aria-hidden="true">
          {[0, 1, 2].map((i) => <div key={i} className="wa-memories__skeleton" />)}
        </div>
      )}

      {!loading && !error && items.length === 0 && (
        <div className="wa-memories__empty">
          <div className="wa-memories__empty-logo"><Logo variant="mark" size={72} animated /></div>
          <h2>{searching || tag ? 'No matching scenes' : 'No memories yet'}</h2>
          <p className="wa-memories__empty-hand">
            {searching || tag ? 'nothing pinned under that name… yet ♡' : 'a blank page, waiting for its first pin ♡'}
          </p>
          <p>{searching || tag
            ? 'Nothing saved matches that search yet. Try a supported category, lower the confidence filter, or clear the tag.'
            : 'Capture or import a photo of a space and it will appear here once detection finishes.'}</p>
          <span className="wa-memories__empty-slogan">WHEREABOUTS — Your world, remembered.</span>
          <br />
          {searching || tag ? (
            <button type="button" className="wa-memories__btn wa-memories__btn--ghost"
              onClick={() => { setInput(''); setTag(''); setMinConfidence(0); }}>Clear search and filters</button>
          ) : (
            <Link className="wa-memories__btn" to="/capture">Capture your first scene</Link>
          )}
        </div>
      )}

      {!loading && !error && groups.length > 0 && (
      <div className="wa-memories__timeline">
      {groups.map(([day, dayItems], groupIdx) => (
        <section key={day} className="wa-memories__group" aria-label={`Scenes from ${day}`}>
          <h2 className="wa-memories__day">
            <span className="wa-memories__day-pin" aria-hidden="true" />
            {day}
          </h2>
          <div className="wa-memories__rows">
            {dayItems.map((item, cardIdx) => {
              const { scene, detectionId, matchReason, detectionLabel, confidence, matchKind, score, timestampMs, box } = item;
              const badge = matchKindLabel(matchKind);
              const scoreText = matchScoreLabel(matchKind, score);
              const stamp = searching
                ? matchKind === 'category' ? 'Found' : 'Last seen'
                : groupIdx === 0 && cardIdx === 0 ? 'Last seen' : null;
              return (
              <Link key={`${scene.id}-${detectionId ?? 'scene'}-${timestampMs ?? ''}`} className="wa-memories__card"
                style={{ ['--tilt' as string]: `${[-0.7, 0.6, -0.5, 0.8][cardIdx % 4]}deg`, animationDelay: `${Math.min(cardIdx, 11) * 0.07}s` }}
                to={detailHref(item)}>
                <span className="wa-memories__node" aria-hidden="true" />
                <span className="wa-memories__thumbwrap">
                  <span className="wa-memories__tape" aria-hidden="true" />
                  <img className="wa-memories__thumb" src={sceneThumbnailUrl(scene.id)}
                    alt={`Thumbnail of ${scene.title || 'saved scene'}`} loading="lazy" />
                  {box && <EvidenceCircle box={box} label={detectionLabel} />}
                  <span className="wa-memories__thumb-caption">
                    {scene.place_name || 'somewhere at home'} — {fmtDate(scene.captured_at || scene.created_at)}
                  </span>
                  {scene.detection_count != null && (
                    <span className="wa-memories__count">
                      <MapPin size={12} aria-hidden="true" /> {scene.detection_count} pinned
                    </span>
                  )}
                </span>
                <span className="wa-memories__body">
                  <span className="wa-memories__title-row">
                    <span className="wa-memories__title">{scene.title || 'Untitled scene'}</span>
                    {stamp && (
                      <span className={`wa-memories__stamp${stamp === 'Found' ? ' wa-memories__stamp--found' : ''}`}
                        style={{ animationDelay: `${0.35 + Math.min(cardIdx, 8) * 0.09}s` }}>
                        {stamp}
                      </span>
                    )}
                  </span>
                  <span className="wa-memories__sub">
                    {scene.place_name ? `${scene.place_name} · ` : ''}
                    {fmtDate(scene.captured_at || scene.created_at)} · {scene.status}
                    {scene.media_type === 'video' ? ' · video' : ''}
                    {scene.detection_count != null ? ` · ${scene.detection_count} detection${scene.detection_count === 1 ? '' : 's'}` : ''}
                  </span>
                  {(badge || timestampMs != null) && (
                    <span className="wa-memories__badges">
                      {badge && <span className={matchKindClass(matchKind)}>{badge}</span>}
                      {scoreText && score != null && (
                        <span className="wa-memories__score">
                          <span className="wa-memories__score-bar" aria-hidden="true">
                            <span
                              className="wa-memories__score-fill"
                              style={{ ['--score' as string]: Math.max(0, Math.min(1, score)) }}
                            />
                          </span>
                          <span className="wa-memories__sub">{scoreText}</span>
                        </span>
                      )}
                      {timestampMs != null && (
                        <span className="wa-memories__timestamp-chip">
                          ▶ {formatTimestampMs(timestampMs)} in the video
                        </span>
                      )}
                    </span>
                  )}
                  {scene.top_labels?.length > 0 && (
                    <span className="wa-memories__labels">
                      {scene.top_labels.slice(0, 5).map((label) => (
                        <span key={label} className="wa-memories__label">{label}</span>
                      ))}
                    </span>
                  )}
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
              );
            })}
          </div>
        </section>
      ))}
      <p className="wa-memories__thread-end" aria-hidden="true">
        You remembered {total} {total === 1 ? 'scene' : 'scenes'} along this thread. ♡
      </p>
      </div>
      )}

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
