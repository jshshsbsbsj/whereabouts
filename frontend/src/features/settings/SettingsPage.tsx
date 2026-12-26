import { useCallback, useEffect, useRef, useState } from 'react';
import { backupDownloadUrl, cleanupCache, deleteAllData, exportBackup, getHealth, getInsightsSummary, getModelStatus, getSettings, installModel, restoreBackup, updateSettings } from '../../lib/api';
import type { Settings, Health, InsightsSummary, ModelStatus } from '../../lib/types';
import './settings.css';

function fmtBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB'];
  const i = Math.min(units.length - 1, Math.floor(Math.log(bytes) / Math.log(1024)));
  return `${(bytes / 1024 ** i).toFixed(i === 0 ? 0 : 1)} ${units[i]}`;
}
const errText = (e: unknown) => (e instanceof Error ? e.message : 'Something went wrong.');

export function applyReducedMotion(on: boolean) {
  document.documentElement.dataset.reducedMotion = on ? 'true' : 'false';
  try { localStorage.setItem('whereabouts-reduced-motion', on ? 'true' : 'false'); } catch { /* private mode */ }
}

export default function SettingsPage() {
  const [settings, setSettings] = useState<Settings | null>(null);
  const [model, setModel] = useState<ModelStatus | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [insights, setInsights] = useState<InsightsSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [backup, setBackup] = useState<{ filename: string; size_bytes: number; created_at: string } | null>(null);
  const [restoreFile, setRestoreFile] = useState<File | null>(null);
  const [restoreConfirmed, setRestoreConfirmed] = useState(false);
  const [deleteText, setDeleteText] = useState('');
  const fileRef = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    setLoading(true);
    const [s, m, h, i] = await Promise.allSettled([getSettings(), getModelStatus(), getHealth(), getInsightsSummary()]);
    if (s.status === 'fulfilled') { setSettings(s.value); applyReducedMotion(Boolean(s.value.reduced_motion)); }
    else setError(errText(s.reason));
    if (m.status === 'fulfilled') setModel(m.value);
    if (h.status === 'fulfilled') setHealth(h.value);
    if (i.status === 'fulfilled') setInsights(i.value);
    setLoading(false);
  }, []);

  useEffect(() => { void load(); }, [load]);

  async function patch(partial: Partial<Settings>, label: string) {
    if (!settings) return;
    const previous = settings;
    setSettings({ ...settings, ...partial });
    setBusy(label); setNotice(null); setError(null);
    try {
      const saved = await updateSettings(partial);
      setSettings(saved);
      if (partial.reduced_motion !== undefined) applyReducedMotion(Boolean(saved.reduced_motion));
      setNotice('Settings saved on this device.');
    } catch (e) {
      setSettings(previous);
      if (partial.reduced_motion !== undefined) applyReducedMotion(Boolean(previous.reduced_motion));
      setError(errText(e));
    } finally { setBusy(null); }
  }

  async function handleInstallModel() {
    setBusy('install'); setNotice(null); setError(null);
    try {
      const status = await installModel();
      setModel(status);
      setNotice(status.state === 'ready' ? 'Model installed and ready. Detection now runs fully on this device.' : `Model status: ${status.state}. ${status.detail ?? ''}`);
      void load();
    } catch (e) { setError(`Model install failed: ${errText(e)} Check your connection and try again — the rest of the app still works.`); }
    finally { setBusy(null); }
  }

  async function handleExportBackup() {
    setBusy('export'); setNotice(null); setError(null);
    try {
      const res = await exportBackup();
      setBackup(res);
      setNotice(`Backup created (${fmtBytes(res.size_bytes)}). Download it and keep it somewhere safe — it contains your scene photos and detections.`);
    } catch (e) { setError(errText(e)); } finally { setBusy(null); }
  }

  async function restore() {
    if (!restoreFile || !restoreConfirmed) return;
    setBusy('restore'); setNotice(null); setError(null);
    try {
      const res = await restoreBackup(restoreFile);
      setNotice(`Backup restored: ${res.restored_scenes} scene${res.restored_scenes === 1 ? '' : 's'} recovered.`);
      setRestoreFile(null); setRestoreConfirmed(false);
      if (fileRef.current) fileRef.current.value = '';
      void load();
    } catch (e) { setError(`Restore failed, nothing was changed: ${errText(e)}`); }
    finally { setBusy(null); }
  }

  async function cleanup() {
    setBusy('cleanup'); setNotice(null); setError(null);
    try {
      const res = await cleanupCache();
      setNotice(`Cache cleanup removed ${fmtBytes(res.removed_bytes)}. Your scene library was not touched.`);
      void load();
    } catch (e) { setError(errText(e)); } finally { setBusy(null); }
  }

  async function deleteAll() {
    if (deleteText !== 'DELETE') return;
    setBusy('delete-all'); setNotice(null); setError(null);
    try {
      await deleteAllData();
      setDeleteText('');
      setNotice('All scenes, photos and detections were deleted from this device. Your settings were kept.');
      void load();
    } catch (e) { setError(errText(e)); } finally { setBusy(null); }
  }

  if (loading) return <main className="wa-settings"><h1>Settings</h1><p className="wa-settings__muted" aria-live="polite">Loading settings…</p></main>;

  return (
    <main className="wa-settings">
      <h1>Settings</h1>
      <p className="wa-settings__lede">Detection, storage and privacy controls for this device.</p>

      {notice && <div className="wa-settings__notice" role="status">{notice}</div>}
      {error && <div className="wa-settings__notice wa-settings__notice--error" role="alert">{error}</div>}

      <section className="wa-settings__panel" aria-label="Privacy">
        <h2>Private by design — local only</h2>
        <p>
          Your photos, detections and settings stay on this device. Detection runs locally with an
          on-device model: no account, no cloud upload, no telemetry, and no facial recognition.
          The only network action is downloading model weights when you explicitly press
          “Install model” below. Backups are files you create and control.
        </p>
      </section>

      {settings && (
        <section className="wa-settings__panel" aria-label="Detection settings">
          <h2>Detection</h2>
          <div className="wa-settings__field">
            <label htmlFor="wa-set-confidence">
              Confidence threshold: {Math.round(settings.confidence_threshold * 100)}%
            </label>
            <input id="wa-set-confidence" type="range" min={0.05} max={0.9} step={0.01}
              value={settings.confidence_threshold}
              aria-describedby="wa-set-confidence-help"
              onChange={(e) => setSettings({ ...settings, confidence_threshold: Number(e.target.value) })}
              onMouseUp={(e) => void patch({ confidence_threshold: Number((e.target as HTMLInputElement).value) }, 'confidence')}
              onTouchEnd={(e) => void patch({ confidence_threshold: Number((e.target as HTMLInputElement).value) }, 'confidence')}
              onKeyUp={(e) => void patch({ confidence_threshold: Number((e.target as HTMLInputElement).value) }, 'confidence')} />
            <span id="wa-set-confidence-help" className="wa-settings__muted">
              Lower finds more, including more mistakes. Higher is stricter and may miss small items. Default 35%. Applies to new detections; use Retry on a scene to re-run it.
            </span>
          </div>

          <div className="wa-settings__field">
            <label htmlFor="wa-set-size">Inference image size</label>
            <select id="wa-set-size" value={settings.inference_size}
              onChange={(e) => void patch({ inference_size: Number(e.target.value) }, 'size')}>
              <option value={320}>320 px — fastest</option>
              <option value={416}>416 px — balanced (recommended)</option>
              <option value={512}>512 px — slower, may find smaller items</option>
              <option value={640}>640 px — slowest</option>
            </select>
            <span className="wa-settings__muted">Larger sizes use more CPU time per photo on this laptop.</span>
          </div>

          <div className="wa-settings__field">
            <label htmlFor="wa-set-variant">Model variant</label>
            <select id="wa-set-variant" value={settings.model_variant}
              onChange={(e) => void patch({ model_variant: e.target.value as Settings['model_variant'] }, 'variant')}>
              <option value="nano">YOLOX-Nano — small download, fastest</option>
              <option value="tiny">YOLOX-Tiny — larger, usually more accurate</option>
            </select>
            <span className="wa-settings__muted">After changing variant, install the model below if it is not already present.</span>
          </div>

          <label className="wa-settings__check">
            <input type="checkbox" checked={Boolean(settings.reduced_motion)}
              onChange={(e) => { applyReducedMotion(e.target.checked); void patch({ reduced_motion: e.target.checked }, 'motion'); }} />
            <span><strong>Reduce motion</strong><br />
              <span className="wa-settings__muted">Turns off animations in this app. Saved here and remembered in this browser.</span></span>
          </label>
          {busy && <p className="wa-settings__muted" aria-live="polite">Saving…</p>}
        </section>
      )}

      <section className="wa-settings__panel" aria-label="Model status">
        <h2>Detection model</h2>
        {model ? (
          <>
            <dl className="wa-settings__facts">
              <dt>Name</dt><dd>{model.name} ({model.provider_id})</dd>
              <dt>Status</dt><dd><span className="wa-settings__pill">{model.state.replace(/_/g, ' ')}</span>{model.detail ? ` — ${model.detail}` : ''}</dd>
              <dt>Download size</dt><dd>{model.download_size_mb != null ? `about ${model.download_size_mb} MB` : '—'}</dd>
              <dt>Licence</dt><dd>{model.license || '—'}</dd>
            </dl>
            {model.state !== 'ready' && (
              <div className="wa-settings__row">
                <button type="button" className="wa-settings__btn" disabled={busy === 'install'} onClick={() => void handleInstallModel()}>
                  {busy === 'install' ? 'Downloading and verifying…' : 'Install model'}
                </button>
                <span className="wa-settings__muted">Downloads weights once, verifies the checksum, then works offline.</span>
              </div>
            )}
          </>
        ) : <p className="wa-settings__muted">Model status unavailable right now. Check Diagnostics below.</p>}
      </section>

      <section className="wa-settings__panel" aria-label="Storage and backup">
        <h2>Storage &amp; backup</h2>
        {insights && (
          <dl className="wa-settings__facts">
            <dt>Total used</dt><dd>{fmtBytes(insights.storage.total_bytes)}</dd>
            <dt>Scene library</dt><dd>{fmtBytes(insights.storage.library_bytes)}</dd>
            <dt>Thumbnails</dt><dd>{fmtBytes(insights.storage.thumbnails_bytes)}</dd>
            <dt>Annotated</dt><dd>{fmtBytes(insights.storage.annotated_bytes)}</dd>
            <dt>Models</dt><dd>{fmtBytes(insights.storage.models_bytes)}</dd>
            <dt>Backups</dt><dd>{fmtBytes(insights.storage.backups_bytes)}</dd>
          </dl>
        )}
        <div className="wa-settings__row">
          <button type="button" className="wa-settings__btn" disabled={busy === 'export'} onClick={() => void handleExportBackup()}>
            {busy === 'export' ? 'Creating backup…' : 'Export backup'}
          </button>
          <button type="button" className="wa-settings__btn wa-settings__btn--ghost" disabled={busy === 'cleanup'} onClick={() => void cleanup()}>
            {busy === 'cleanup' ? 'Cleaning…' : 'Clean up cache'}
          </button>
        </div>
        {backup && (
          <p>Latest backup: <strong>{backup.filename}</strong> ({fmtBytes(backup.size_bytes)}){' '}
            <a className="wa-settings__btn wa-settings__btn--ghost" href={backupDownloadUrl(backup.filename)} download>
              Download backup
            </a>
          </p>
        )}
        <p className="wa-settings__muted">Cache cleanup removes temporary files and orphan thumbnails only — never your scene library.</p>

        <h3>Restore from backup</h3>
        <p className="wa-settings__muted">Restoring validates the archive first, then applies it. Export a fresh backup first if you want to keep the current library.</p>
        <div className="wa-settings__field">
          <label htmlFor="wa-set-restore">Backup archive file</label>
          <input ref={fileRef} id="wa-set-restore" type="file" accept=".zip,application/zip"
            onChange={(e) => setRestoreFile(e.target.files?.[0] ?? null)} />
        </div>
        <label className="wa-settings__check">
          <input type="checkbox" checked={restoreConfirmed} onChange={(e) => setRestoreConfirmed(e.target.checked)} />
          <span>I understand restoring applies this backup to my local library.</span>
        </label>
        <button type="button" className="wa-settings__btn" disabled={!restoreFile || !restoreConfirmed || busy === 'restore'} onClick={() => void restore()}>
          {busy === 'restore' ? 'Validating and restoring…' : 'Restore backup'}
        </button>
      </section>

      <section className="wa-settings__panel" aria-label="Diagnostics">
        <h2>Diagnostics</h2>
        {health ? (
          <dl className="wa-settings__facts">
            <dt>App version</dt><dd>{health.version}</dd>
            <dt>Service</dt><dd>{health.status}</dd>
            <dt>Database</dt><dd>{health.database}</dd>
            <dt>Storage</dt><dd>{health.storage}</dd>
            <dt>Model</dt><dd>{health.model?.name} · {health.model?.provider} · {health.model?.state}</dd>
            {settings && <><dt>Max upload</dt><dd>{settings.max_upload_mb} MB</dd></>}
          </dl>
        ) : <p className="wa-settings__muted">Health check unavailable — is the local backend running?</p>}
        <button type="button" className="wa-settings__btn wa-settings__btn--ghost" onClick={() => void load()}>Refresh diagnostics</button>
      </section>

      <section className="wa-settings__panel wa-settings__panel--danger" aria-label="Delete all data">
        <h2>Danger zone</h2>
        <p>Delete every scene, photo, detection and backup record from this device. Settings are kept. This cannot be undone — export a backup first if you might want this library back.</p>
        <div className="wa-settings__field">
          <label htmlFor="wa-set-delete">Type DELETE to confirm</label>
          <input id="wa-set-delete" type="text" value={deleteText} autoComplete="off"
            onChange={(e) => setDeleteText(e.target.value)} placeholder="DELETE" />
        </div>
        <button type="button" className="wa-settings__btn wa-settings__btn--danger"
          disabled={deleteText !== 'DELETE' || busy === 'delete-all'} onClick={() => void deleteAll()}>
          {busy === 'delete-all' ? 'Deleting everything…' : 'Delete all my data'}
        </button>
      </section>
    </main>
  );
}
