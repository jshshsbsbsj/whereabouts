import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { deleteScene, getScene, retryScene, sceneImageUrl, updateDetection, updateScene } from '../../lib/api';
import type { Detection, SceneDetail } from '../../lib/types';
import DetectionOverlay from '../../components/DetectionOverlay';
import './detail.css';

function fmtDate(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
}
function errText(e: unknown): string {
  return e instanceof Error ? e.message : 'Something went wrong.';
}
const labelOf = (d: Detection) => d.display_label || d.class_label;

export default function SceneDetailPage() {
  const { id = '' } = useParams();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const [scene, setScene] = useState<SceneDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [variant, setVariant] = useState<'annotated' | 'normalized'>('annotated');
  const [activeId, setActiveId] = useState<string | null>(params.get('detection'));
  const [title, setTitle] = useState('');
  const [note, setNote] = useState('');
  const [tags, setTags] = useState('');
  const [saving, setSaving] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [relabel, setRelabel] = useState<Record<string, string>>({});
  const formDirtyRef = useRef(false);
  const deleteCancelRef = useRef<HTMLButtonElement>(null);
  const focusedDetectionRef = useRef(false);

  const applyScene = useCallback((next: SceneDetail) => {
    setScene(next);
    if (!formDirtyRef.current) {
      setTitle(next.title ?? '');
      setNote(next.note ?? '');
      setTags((next.tags ?? []).join(', '));
    }
  }, []);

  const load = useCallback(async () => {
    try {
      const next = await getScene(id);
      applyScene(next);
      setError(null);
    } catch (e) {
      setError(errText(e));
    } finally {
      setLoading(false);
    }
  }, [id, applyScene]);

  useEffect(() => { setLoading(true); void load(); }, [load]);

  const processing = scene?.status === 'pending' || scene?.status === 'processing';
  useEffect(() => {
    if (!processing) return;
    const t = window.setInterval(() => { void load(); }, 2000);
    return () => window.clearInterval(t);
  }, [processing, load]);

  const visible = useMemo(() => (scene?.detections ?? []).filter((d) => !d.is_hidden), [scene]);
  const hidden = useMemo(() => (scene?.detections ?? []).filter((d) => d.is_hidden), [scene]);

  // ?detection= deep link: highlight and bring its list entry into view once.
  useEffect(() => {
    const wanted = params.get('detection');
    if (!wanted || !scene || focusedDetectionRef.current) return;
    if (scene.detections.some((d) => d.id === wanted)) {
      focusedDetectionRef.current = true;
      setActiveId(wanted);
      window.setTimeout(() => {
        document.getElementById(`wa-det-${CSS.escape(wanted)}`)?.scrollIntoView({ block: 'nearest' });
      }, 50);
    }
  }, [params, scene]);

  useEffect(() => {
    if (confirmDelete) deleteCancelRef.current?.focus();
  }, [confirmDelete]);

  async function saveEdits(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true); setNotice(null);
    try {
      const next = await updateScene(id, {
        title: title.trim(),
        note: note.trim(),
        tags: tags.split(',').map((t) => t.trim()).filter(Boolean),
      });
      formDirtyRef.current = false;
      applyScene(next);
      setNotice('Scene details saved.');
    } catch (err) { setError(errText(err)); } finally { setSaving(false); }
  }

  async function patchDetection(det: Detection, patch: { display_label?: string; is_hidden?: boolean }) {
    setBusy(det.id); setNotice(null);
    try {
      const updated = await updateDetection(det.id, patch);
      setScene((prev) => prev ? { ...prev, detections: prev.detections.map((d) => (d.id === updated.id ? updated : d)) } : prev);
      setNotice(patch.is_hidden === true ? `“${labelOf(det)}” hidden from this scene.` : patch.is_hidden === false ? `“${labelOf(det)}” shown again.` : 'Detection label updated.');
    } catch (err) { setError(errText(err)); } finally { setBusy(null); }
  }

  async function retry() {
    setBusy('retry'); setNotice(null);
    try {
      const next = await retryScene(id);
      formDirtyRef.current = false;
      applyScene(next);
      setNotice('Detection queued again. Existing results stay until the new run succeeds.');
    } catch (err) { setError(errText(err)); } finally { setBusy(null); }
  }

  async function remove() {
    setBusy('delete');
    try {
      await deleteScene(id);
      navigate('/memories');
    } catch (err) { setError(errText(err)); setBusy(null); setConfirmDelete(false); }
  }

  if (loading) {
    return <main className="wa-detail"><p className="wa-detail__muted" aria-live="polite">Loading scene…</p><div className="wa-detail__skeleton" aria-hidden="true" /></main>;
  }
  if (error && !scene) {
    return (
      <main className="wa-detail">
        <Link className="wa-detail__back" to="/memories">← Back to Memories</Link>
        <div className="wa-detail__notice wa-detail__notice--error" role="alert" style={{ marginTop: 18 }}>
          <h1>Couldn’t load this scene</h1><p>{error}</p>
          <button type="button" className="wa-detail__btn" onClick={() => { setLoading(true); void load(); }}>Try again</button>
        </div>
      </main>
    );
  }
  if (!scene) return null;

  const renderDetection = (det: Detection) => (
    <li key={det.id}>
      <button type="button" id={`wa-det-${det.id}`} className="wa-detail__det"
        aria-pressed={activeId === det.id}
        aria-label={`${labelOf(det)}, ${Math.round(det.confidence * 100)} percent confidence. Highlight in image.`}
        onClick={() => setActiveId(activeId === det.id ? null : det.id)}
        onFocus={() => setActiveId(det.id)}
        onMouseEnter={() => setActiveId(det.id)}>
        <span>{labelOf(det)}{det.display_label && det.display_label !== det.class_label ? <span className="wa-detail__muted"> (detected as {det.class_label})</span> : null}</span>
        <span className="wa-detail__conf">{Math.round(det.confidence * 100)}%</span>
      </button>
      {activeId === det.id && (
        <div className="wa-detail__det-actions">
          <label className="wa-detail__muted" htmlFor={`wa-relabel-${det.id}`}>Rename label</label>
          <input id={`wa-relabel-${det.id}`} type="text" value={relabel[det.id] ?? labelOf(det)}
            onChange={(e) => setRelabel((p) => ({ ...p, [det.id]: e.target.value }))} />
          <button type="button" className="wa-detail__btn wa-detail__btn--ghost" disabled={busy === det.id || !(relabel[det.id] ?? '').trim()}
            onClick={() => void patchDetection(det, { display_label: (relabel[det.id] ?? '').trim() })}>Save label</button>
          <button type="button" className="wa-detail__btn wa-detail__btn--ghost" disabled={busy === det.id}
            onClick={() => void patchDetection(det, { is_hidden: !det.is_hidden })}>
            {det.is_hidden ? 'Show detection' : 'Hide detection'}
          </button>
        </div>
      )}
    </li>
  );

  return (
    <main className="wa-detail">
      <Link className="wa-detail__back" to="/memories">← Back to Memories</Link>
      <h1>{scene.title || 'Untitled scene'}</h1>
      <p className="wa-detail__sub">
        Captured {fmtDate(scene.captured_at || scene.created_at)} · Status: {scene.status}
        {scene.is_demo ? ' · Demo scene' : ''}
      </p>

      {processing && <div className="wa-detail__notice" role="status">Detection is {scene.status}. This page refreshes automatically every few seconds.</div>}
      {scene.status === 'failed' && (
        <div className="wa-detail__notice wa-detail__notice--error" role="alert">
          Detection failed{scene.processing_error_code ? ` (${scene.processing_error_code})` : ''}. The photo is saved — you can retry detection.
        </div>
      )}
      {scene.status === 'skipped' && <div className="wa-detail__notice" role="status">Detection was skipped for this scene. You can run it now with Retry.</div>}
      {notice && <div className="wa-detail__notice" role="status">{notice}</div>}
      {error && <div className="wa-detail__notice wa-detail__notice--error" role="alert">{error}</div>}

      <div className="wa-detail__layout">
        <div>
          <section className="wa-detail__panel" aria-label="Scene image and detection evidence">
            <div className="wa-detail__toggle" role="group" aria-label="Image view">
              <button type="button" className="wa-detail__btn wa-detail__btn--ghost" aria-pressed={variant === 'annotated'} onClick={() => setVariant('annotated')}>Annotated</button>
              <button type="button" className="wa-detail__btn wa-detail__btn--ghost" aria-pressed={variant === 'normalized'} onClick={() => setVariant('normalized')}>Clean photo</button>
            </div>
            <div className="wa-detail__stage">
              <img className="wa-detail__img" alt={`${variant === 'annotated' ? 'Annotated' : 'Clean'} photo of ${scene.title || 'saved scene'}`}
                src={sceneImageUrl(scene.id, variant)} />
              {variant === 'normalized' && (
                <DetectionOverlay detections={visible} activeId={activeId} highlightedId={activeId} onSelect={setActiveId} />
              )}
            </div>
            <p className="wa-detail__muted">
              Boxes show where categories were detected in this saved scene. They describe this
              photo at capture time, not where anything is now.
            </p>
          </section>

          <section className="wa-detail__panel" aria-label="Edit scene details">
            <h2>Scene details</h2>
            <form className="wa-detail__form" onSubmit={saveEdits}>
              <label>Title
                <input type="text" value={title} onChange={(e) => { formDirtyRef.current = true; setTitle(e.target.value); }} placeholder="e.g. Desk before leaving" />
              </label>
              <label>Note
                <textarea rows={3} value={note} onChange={(e) => { formDirtyRef.current = true; setNote(e.target.value); }} placeholder="Anything future-you should know about this scene" />
              </label>
              <label>Tags (comma separated)
                <input type="text" value={tags} onChange={(e) => { formDirtyRef.current = true; setTags(e.target.value); }} placeholder="desk, travel, kitchen" />
              </label>
              <div className="wa-detail__row">
                <button type="submit" className="wa-detail__btn" disabled={saving}>{saving ? 'Saving…' : 'Save details'}</button>
                <button type="button" className="wa-detail__btn wa-detail__btn--ghost" disabled={busy === 'retry' || processing} onClick={() => void retry()}>
                  {busy === 'retry' ? 'Queueing…' : 'Retry detection'}
                </button>
                <button type="button" className="wa-detail__btn wa-detail__btn--danger" onClick={() => setConfirmDelete(true)}>Delete scene</button>
              </div>
            </form>
          </section>
        </div>

        <div>
          <section className="wa-detail__panel" aria-label="Detections in this scene">
            <h2>Detections ({visible.length})</h2>
            {visible.length === 0 ? (
              <p className="wa-detail__muted">{processing ? 'Waiting for detection to finish…' : 'No categories were detected in this scene at the current confidence threshold. That does not mean nothing was there — small or hidden items are easy to miss.'}</p>
            ) : (
              <ul className="wa-detail__list">{visible.map(renderDetection)}</ul>
            )}
            {hidden.length > 0 && (
              <>
                <h2 style={{ marginTop: 20 }}>Hidden ({hidden.length})</h2>
                <ul className="wa-detail__list">{hidden.map(renderDetection)}</ul>
              </>
            )}
          </section>

          <section className="wa-detail__panel" aria-label="Detection provenance">
            <h2>How this was detected</h2>
            <dl className="wa-detail__facts">
              <dt>Provider</dt><dd>{scene.provider_id || '—'}</dd>
              <dt>Model</dt><dd>{scene.model_name || '—'}</dd>
              <dt>Inference time</dt><dd>{scene.inference_ms != null ? `${Math.round(scene.inference_ms)} ms on this device` : '—'}</dd>
              <dt>Image size</dt><dd>{scene.width && scene.height ? `${scene.width} × ${scene.height} px` : '—'}</dd>
              <dt>Captured</dt><dd>{fmtDate(scene.captured_at)}</dd>
              <dt>Saved</dt><dd>{fmtDate(scene.created_at)}</dd>
              <dt>Tags</dt><dd>{scene.tags?.length ? scene.tags.join(', ') : '—'}</dd>
            </dl>
            <p className="wa-detail__muted">Detection ran locally on this device. Nothing was uploaded.</p>
          </section>
        </div>
      </div>

      {confirmDelete && (
        <div className="wa-detail__modal-backdrop" onClick={() => setConfirmDelete(false)}>
          <div className="wa-detail__modal" role="alertdialog" aria-modal="true" aria-labelledby="wa-del-title" aria-describedby="wa-del-desc"
            onClick={(e) => e.stopPropagation()}
            onKeyDown={(e) => { if (e.key === 'Escape') setConfirmDelete(false); }}>
            <h2 id="wa-del-title">Delete this scene?</h2>
            <p id="wa-del-desc">“{scene.title || 'Untitled scene'}”, its photo and its detections will be permanently removed from this device. This cannot be undone.</p>
            <div className="wa-detail__row">
              <button ref={deleteCancelRef} type="button" className="wa-detail__btn wa-detail__btn--ghost" onClick={() => setConfirmDelete(false)}>Keep scene</button>
              <button type="button" className="wa-detail__btn wa-detail__btn--danger" disabled={busy === 'delete'} onClick={() => void remove()}>
                {busy === 'delete' ? 'Deleting…' : 'Delete permanently'}
              </button>
            </div>
          </div>
        </div>
      )}
    </main>
  );
}
