import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { getInsightsSummary } from '../../lib/api';
import type { InsightsSummary } from '../../lib/types';
import type { CSSProperties } from 'react';
import { Camera, Eye, HardDrive, Hourglass, Sparkles } from 'lucide-react';
import Logo from '../../components/Logo';
import './insights.css';

function fmtBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB'];
  const i = Math.min(units.length - 1, Math.floor(Math.log(bytes) / Math.log(1024)));
  return `${(bytes / 1024 ** i).toFixed(i === 0 ? 0 : 1)} ${units[i]}`;
}
function fmtDate(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
}

export default function InsightsPage() {
  const [data, setData] = useState<InsightsSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true); setError(null);
    try { setData(await getInsightsSummary()); }
    catch (e) { setError(e instanceof Error ? e.message : 'Could not load insights.'); }
    finally { setLoading(false); }
  }, []);

  useEffect(() => { void load(); }, [load]);

  if (loading) return <main className="wa-insights"><header className="wa-in-hero"><p className="wa-in-eyebrow">✦ Insights</p><h1>Insights</h1></header><p className="wa-insights__muted" aria-live="polite">Loading your local aggregates…</p></main>;
  if (error || !data) {
    return (
      <main className="wa-insights">
        <header className="wa-in-hero"><p className="wa-in-eyebrow">✦ Insights</p><h1>Insights</h1></header>
        <div className="wa-insights__empty" role="alert"><Logo variant="mark" size={56} animated /><h2>Couldn’t load insights</h2><p>{error}</p>
          <button type="button" className="wa-insights__btn" onClick={() => void load()}>Try again</button></div>
      </main>
    );
  }

  const maxTop = Math.max(1, ...data.top_categories.map((c) => c.count));
  const storageRows: Array<[string, number]> = [
    ['Scene library', data.storage.library_bytes],
    ['Thumbnails', data.storage.thumbnails_bytes],
    ['Annotated images', data.storage.annotated_bytes],
    ['Models', data.storage.models_bytes],
    ['Backups', data.storage.backups_bytes],
  ];
  const maxStorage = Math.max(1, ...storageRows.map(([, v]) => v));

  return (
    <main className="wa-insights">
      <header className="wa-in-hero">
        <p className="wa-in-eyebrow">✦ Insights</p>
        <h1>Your world, <span className="wa-in-title-grad">in numbers.</span></h1>
        <svg className="wa-in-underline" viewBox="0 0 340 10" aria-hidden="true"><path d="M4 7 C 90 2, 240 2, 336 6" /></svg>
        <p className="wa-insights__lede">
          Real aggregates from scenes saved on this device — nothing estimated, nothing uploaded.
          “Last detected” means last detected in a saved scene.
        </p>
        <span className="wa-in-hand">counted by hand, kept at home</span>
      </header>

      {data.total_scenes === 0 ? (
        <div className="wa-insights__empty">
          <Logo variant="mark" size={72} animated />
          <h2>No scenes yet</h2>
          <p>Insights appear after your first scene is captured and detection finishes.</p>
          <Link className="wa-insights__btn" to="/capture">Capture your first scene</Link>
          <p className="wa-in-slogan">WHEREABOUTS — <span>Your world, remembered.</span></p>
        </div>
      ) : (
        <>
          <div className="wa-insights__cards">
            <div className="wa-insights__card" style={{ '--i': 0 } as CSSProperties}><span className="wa-in-card-icon" aria-hidden="true"><Camera size={22} /></span><div className="wa-insights__num">{data.total_scenes}</div><div className="wa-insights__label">Saved scenes</div></div>
            <div className="wa-insights__card" style={{ '--i': 1 } as CSSProperties}><span className="wa-in-card-icon" aria-hidden="true"><Eye size={22} /></span><div className="wa-insights__num">{data.total_detections}</div><div className="wa-insights__label">Detections recorded</div></div>
            <div className="wa-insights__card" style={{ '--i': 2 } as CSSProperties}><span className="wa-in-card-icon" aria-hidden="true"><Sparkles size={22} /></span><div className="wa-insights__num">{data.scenes_this_week}</div><div className="wa-insights__label">Scenes saved this week</div></div>
            <div className="wa-insights__card" style={{ '--i': 3 } as CSSProperties}><span className="wa-in-card-icon" aria-hidden="true"><Hourglass size={22} /></span><div className="wa-insights__num">{data.pending_jobs}</div><div className="wa-insights__label">Detection jobs pending</div></div>
            <div className="wa-insights__card" style={{ '--i': 4 } as CSSProperties}><span className="wa-in-card-icon" aria-hidden="true"><HardDrive size={22} /></span><div className="wa-insights__num">{fmtBytes(data.storage.total_bytes)}</div><div className="wa-insights__label">Local storage used</div></div>
          </div>

          <div className="wa-insights__grid">
            <section className="wa-insights__panel" style={{ '--i': 0 } as CSSProperties} aria-label="Most detected categories">
              <h2>Most detected categories</h2>
              {data.top_categories.length === 0 ? <p className="wa-insights__muted">No detections recorded yet.</p> : data.top_categories.map((c, i) => (
                <div className="wa-insights__bar-row" key={c.label} style={{ '--i': i } as CSSProperties}>
                  <div className="wa-insights__bar-head">
                    <Link to={`/memories?q=${encodeURIComponent(c.label)}`}>{c.label}</Link>
                    <span>{c.count} detection{c.count === 1 ? '' : 's'}</span>
                  </div>
                  <div className="wa-insights__bar" role="img" aria-label={`${c.label}: ${c.count} detections`}>
                    <div className="wa-insights__bar-fill" style={{ width: `${Math.round((c.count / maxTop) * 100)}%` }} />
                  </div>
                </div>
              ))}
            </section>

            <section className="wa-insights__panel" style={{ '--i': 1 } as CSSProperties} aria-label="Recently detected categories">
              <h2>Recently detected</h2>
              {data.recent_categories.length === 0 ? <p className="wa-insights__muted">Nothing detected yet.</p> : (
                <ul className="wa-insights__list">
                  {data.recent_categories.map((c, i) => (
                    <li key={`${c.label}-${c.last_seen_at}`} style={{ '--i': i } as CSSProperties}>
                      <Link to={`/memories?q=${encodeURIComponent(c.label)}`}>{c.label}</Link>
                      <span className="wa-insights__muted">last detected in a saved scene · {fmtDate(c.last_seen_at)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="wa-insights__panel" style={{ '--i': 2 } as CSSProperties} aria-label="Storage breakdown">
              <h2>Storage on this device</h2>
              <p className="wa-insights__muted">Total: <strong>{fmtBytes(data.storage.total_bytes)}</strong></p>
              {storageRows.map(([label, bytes], i) => (
                <div className="wa-insights__bar-row" key={label} style={{ '--i': i } as CSSProperties}>
                  <div className="wa-insights__bar-head"><span>{label}</span><span>{fmtBytes(bytes)}</span></div>
                  <div className="wa-insights__bar" role="img" aria-label={`${label}: ${fmtBytes(bytes)}`}>
                    <div className="wa-insights__bar-fill" style={{ width: `${Math.round((bytes / maxStorage) * 100)}%` }} />
                  </div>
                </div>
              ))}
              <p className="wa-insights__muted">Manage backups and cache cleanup in <Link to="/settings">Settings</Link>.</p>
            </section>
          </div>
        </>
      )}
    </main>
  );
}
