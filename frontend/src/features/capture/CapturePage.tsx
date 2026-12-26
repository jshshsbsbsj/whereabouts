import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type DragEvent,
  type FormEvent,
} from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertTriangle,
  ArrowRight,
  Camera,
  Check,
  ImagePlus,
  Loader2,
  RotateCcw,
  ScanEye,
  Upload,
  X,
} from 'lucide-react';
import {
  ApiError,
  createScene,
  getModelStatus,
  getScene,
  retryScene,
  sceneImageUrl,
} from '../../lib/api';
import { formatBytes, formatConfidence, prettyLabel } from '../../lib/format';
import DetectionOverlay from '../../components/DetectionOverlay';
import StatusPill from '../../components/StatusPill';
import { useToast } from '../../components/Toast';

const ACCEPTED = ['image/jpeg', 'image/png', 'image/webp'];
const MAX_BYTES = 25 * 1024 * 1024;

type Phase = 'idle' | 'uploading' | 'saved';

export default function CapturePage() {
  const [searchParams] = useSearchParams();
  const importMode = searchParams.get('mode') === 'import';
  const queryClient = useQueryClient();
  const { toast } = useToast();

  const [file, setFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [title, setTitle] = useState('');
  const [note, setNote] = useState('');
  const [tagsInput, setTagsInput] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const [phase, setPhase] = useState<Phase>('idle');
  const [savedId, setSavedId] = useState<string | null>(null);
  const [selectedDet, setSelectedDet] = useState<string | null>(null);
  const [view, setView] = useState<'overlay' | 'annotated'>('overlay');

  const [cameraOpen, setCameraOpen] = useState(false);
  const [cameraError, setCameraError] = useState<string | null>(null);
  const [cameraStarting, setCameraStarting] = useState(false);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const previewRef = useRef<string | null>(null);

  const model = useQuery({ queryKey: ['model-status'], queryFn: getModelStatus });

  const scene = useQuery({
    queryKey: ['scene', savedId],
    queryFn: () => getScene(savedId as string),
    enabled: savedId !== null,
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status === 'pending' || status === 'processing' ? 2000 : false;
    },
  });

  const stopCamera = useCallback(() => {
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    if (videoRef.current) videoRef.current.srcObject = null;
    setCameraOpen(false);
  }, []);

  // Stop camera tracks and revoke the preview URL on unmount.
  useEffect(() => {
    return () => {
      streamRef.current?.getTracks().forEach((track) => track.stop());
      if (previewRef.current) URL.revokeObjectURL(previewRef.current);
    };
  }, []);

  // Attach the stream once the <video> element exists.
  useEffect(() => {
    if (cameraOpen && videoRef.current && streamRef.current) {
      videoRef.current.srcObject = streamRef.current;
      void videoRef.current.play().catch(() => undefined);
    }
  }, [cameraOpen]);

  const acceptFile = useCallback((candidate: File) => {
    if (!ACCEPTED.includes(candidate.type)) {
      setError('That file type isn’t supported. Please choose a JPEG, PNG, or WebP photo.');
      return;
    }
    if (candidate.size > MAX_BYTES) {
      setError(`That photo is ${formatBytes(candidate.size)} — the limit is 25 MB.`);
      return;
    }
    if (previewRef.current) URL.revokeObjectURL(previewRef.current);
    const url = URL.createObjectURL(candidate);
    previewRef.current = url;
    setPreviewUrl(url);
    setFile(candidate);
    setError(null);
    setSavedId(null);
    setSelectedDet(null);
    setPhase('idle');
  }, []);

  const onPick = (e: ChangeEvent<HTMLInputElement>) => {
    const picked = e.target.files?.[0];
    if (picked) acceptFile(picked);
    e.target.value = '';
  };

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDragging(false);
    const dropped = e.dataTransfer.files?.[0];
    if (dropped) acceptFile(dropped);
  };

  // Camera starts ONLY from this explicit click — never on page load.
  const startCamera = async () => {
    setCameraError(null);
    if (!navigator.mediaDevices?.getUserMedia) {
      setCameraError('Camera capture isn’t available in this browser. You can still import a photo.');
      return;
    }
    setCameraStarting(true);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: 'environment' } },
        audio: false,
      });
      streamRef.current = stream;
      setCameraOpen(true);
    } catch {
      setCameraError(
        'Camera access was denied or unavailable. That’s fine — importing a photo works just as well.',
      );
    } finally {
      setCameraStarting(false);
    }
  };

  const captureStill = () => {
    const video = videoRef.current;
    if (!video || video.videoWidth === 0) return;
    const canvas = document.createElement('canvas');
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.drawImage(video, 0, 0);
    canvas.toBlob(
      (blob) => {
        if (!blob) {
          setCameraError('Couldn’t capture that frame. Please try again or import a photo.');
          return;
        }
        const captured = new File([blob], `capture-${Date.now()}.jpg`, { type: 'image/jpeg' });
        stopCamera();
        acceptFile(captured);
      },
      'image/jpeg',
      0.92,
    );
  };

  const resetAll = useCallback(() => {
    stopCamera();
    if (previewRef.current) URL.revokeObjectURL(previewRef.current);
    previewRef.current = null;
    setPreviewUrl(null);
    setFile(null);
    setTitle('');
    setNote('');
    setTagsInput('');
    setError(null);
    setCameraError(null);
    setSavedId(null);
    setSelectedDet(null);
    setPhase('idle');
    setView('overlay');
  }, [stopCamera]);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!file || phase === 'uploading') return;
    setError(null);
    setPhase('uploading');
    try {
      const created = await createScene({
        file,
        title,
        note,
        tags: tagsInput.split(','),
        capturedAt: new Date().toISOString(),
      });
      setSavedId(created.id);
      setPhase('saved');
      void queryClient.invalidateQueries({ queryKey: ['scenes'] });
      void queryClient.invalidateQueries({ queryKey: ['insights'] });
    } catch (err) {
      setPhase('idle');
      setError(
        err instanceof ApiError
          ? err.message
          : 'Something went wrong saving this scene. Your photo is still here — try again.',
      );
    }
  };

  const retry = useMutation({
    mutationFn: () => retryScene(savedId as string),
    onSuccess: (detail) => {
      queryClient.setQueryData(['scene', savedId], detail);
      toast('Detection queued again.');
    },
    onError: (err) => {
      toast(err instanceof ApiError ? err.message : 'Retry failed.', 'error');
    },
  });

  const status = scene.data?.status;
  const busy = phase === 'uploading' || status === 'pending' || status === 'processing';
  const detections = [...(scene.data?.detections ?? [])]
    .filter((d) => !d.is_hidden)
    .sort((a, b) => b.confidence - a.confidence);

  const stages: { label: string; state: 'done' | 'active' | 'todo' | 'failed' }[] = [
    {
      label: 'Saving photo locally',
      state: phase === 'uploading' ? 'active' : phase === 'saved' ? 'done' : 'todo',
    },
    {
      label: status === 'pending' ? 'Waiting in the local queue' : 'Queued for detection',
      state:
        status === 'pending'
          ? 'active'
          : phase === 'saved'
            ? 'done'
            : 'todo',
    },
    {
      label:
        status === 'processing'
          ? 'Detecting objects on this computer…'
          : status === 'completed'
            ? 'Detection complete'
            : status === 'failed'
              ? 'Detection failed'
              : status === 'skipped'
                ? 'Detection skipped'
                : 'Detecting objects on this computer',
      state:
        status === 'processing'
          ? 'active'
          : status === 'completed'
            ? 'done'
            : status === 'failed' || status === 'skipped'
              ? 'failed'
              : 'todo',
    },
  ];

  return (
    <>
      <p className="eyebrow">Capture</p>
      <h1 className="page-title">{importMode ? 'Import a scene.' : 'Remember this space.'}</h1>
      <p className="lede">
        One intentional photo at a time. Detection runs locally on this computer, and nothing
        is saved until you choose “Remember this scene”.
      </p>

      {model.data?.state === 'not_installed' ? (
        <div className="alert alert-warn" role="status" style={{ marginTop: 22 }}>
          <AlertTriangle size={18} />
          <span>
            The detection model isn’t installed yet, so detection may be skipped.{' '}
            <Link to="/">Install it from the overview</Link> first for the full experience —
            you can still save scenes now.
          </span>
        </div>
      ) : null}

      <div className="capture-grid">
        <div>
          {cameraOpen ? (
            <div className="camera-view">
              <video ref={videoRef} playsInline muted aria-label="Camera preview" />
              <div className="camera-bar">
                <button type="button" className="btn btn-primary" onClick={captureStill}>
                  <Camera size={17} /> Take photo
                </button>
                <button type="button" className="btn btn-ghost" onClick={stopCamera}>
                  <X size={16} /> Close camera
                </button>
              </div>
            </div>
          ) : phase === 'saved' && scene.data && status === 'completed' ? (
            <div>
              <div className="result-head">
                <StatusPill status="completed" />
                <div className="view-toggle" role="group" aria-label="Result view">
                  <button
                    type="button"
                    className={view === 'overlay' ? 'active' : ''}
                    aria-pressed={view === 'overlay'}
                    onClick={() => setView('overlay')}
                  >
                    Evidence
                  </button>
                  <button
                    type="button"
                    className={view === 'annotated' ? 'active' : ''}
                    aria-pressed={view === 'annotated'}
                    onClick={() => setView('annotated')}
                  >
                    Annotated
                  </button>
                </div>
              </div>
              {view === 'overlay' ? (
                <DetectionOverlay
                  src={sceneImageUrl(scene.data.id, 'normalized')}
                  alt={scene.data.title.trim() || 'Saved scene'}
                  detections={scene.data.detections}
                  selectedId={selectedDet}
                  onSelect={setSelectedDet}
                />
              ) : (
                <img
                  className="preview-img"
                  src={sceneImageUrl(scene.data.id, 'annotated')}
                  alt={`Annotated ${scene.data.title.trim() || 'saved scene'} with detection boxes`}
                />
              )}
              <p className="small muted" style={{ marginTop: 12 }}>
                Boxes show where categories were detected in this saved scene, at capture time.
              </p>
            </div>
          ) : previewUrl ? (
            <div className="preview-wrap">
              <img className="preview-img" src={previewUrl} alt="Scene to remember" />
              {phase !== 'saved' ? (
                <div className="preview-actions">
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    onClick={() => fileInputRef.current?.click()}
                    disabled={busy}
                  >
                    <ImagePlus size={15} /> Choose a different photo
                  </button>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    onClick={resetAll}
                    disabled={busy}
                  >
                    <X size={15} /> Cancel — save nothing
                  </button>
                </div>
              ) : null}
            </div>
          ) : (
            <div
              className={`dropzone${dragging ? ' dragging' : ''}`}
              onDragOver={(e) => {
                e.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={onDrop}
            >
              <div className="empty-icon" aria-hidden="true">
                <ScanEye size={28} />
              </div>
              <h3>Drop a photo here</h3>
              <p>
                JPEG, PNG, or WebP up to 25 MB. The photo stays on this computer; location
                metadata is stripped from the saved copy.
              </p>
              <div className="dropzone-actions">
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => fileInputRef.current?.click()}
                >
                  <Upload size={16} /> Choose a photo
                </button>
                <button
                  type="button"
                  className="btn btn-ghost"
                  onClick={() => void startCamera()}
                  disabled={cameraStarting}
                >
                  {cameraStarting ? <Loader2 size={16} /> : <Camera size={16} />}
                  {cameraStarting ? 'Opening camera…' : 'Use camera'}
                </button>
              </div>
            </div>
          )}

          <input
            ref={fileInputRef}
            type="file"
            accept="image/jpeg,image/png,image/webp"
            onChange={onPick}
            hidden
            aria-label="Choose a photo to remember"
          />

          {cameraError ? (
            <div className="alert alert-warn" role="status" style={{ marginTop: 16 }}>
              <AlertTriangle size={17} />
              <span>{cameraError}</span>
            </div>
          ) : null}
          {error ? (
            <div className="alert alert-error" role="alert" style={{ marginTop: 16 }}>
              <AlertTriangle size={17} />
              <span>{error}</span>
            </div>
          ) : null}
        </div>

        <div className="card card-pad">
          {phase === 'saved' && scene.data ? (
            <>
              <h2 className="section-title">
                {status === 'completed'
                  ? 'Remembered.'
                  : status === 'failed'
                    ? 'Saved, but detection failed.'
                    : status === 'skipped'
                      ? 'Saved without detection.'
                      : 'Remembering…'}
              </h2>
              <ol className="stage-list" aria-live="polite">
                {stages.map((stage, i) => (
                  <li key={stage.label} className={`stage-item ${stage.state}`}>
                    <span className="stage-dot" aria-hidden="true">
                      {stage.state === 'done' ? (
                        <Check size={14} />
                      ) : stage.state === 'failed' ? (
                        <X size={14} />
                      ) : (
                        i + 1
                      )}
                    </span>
                    {stage.label}
                  </li>
                ))}
              </ol>

              {status === 'completed' ? (
                <>
                  <div className="section-head" style={{ margin: '26px 0 12px' }}>
                    <h3 className="section-title" style={{ fontSize: 16 }}>
                      Detected in this scene ({detections.length})
                    </h3>
                  </div>
                  {detections.length > 0 ? (
                    <ul className="detection-list">
                      {detections.map((d) => (
                        <li key={d.id}>
                          <button
                            type="button"
                            className={`detection-row${selectedDet === d.id ? ' selected' : ''}`}
                            aria-pressed={selectedDet === d.id}
                            onClick={() => {
                              setSelectedDet(selectedDet === d.id ? null : d.id);
                              setView('overlay');
                            }}
                          >
                            <span className="det-label">
                              {prettyLabel(d.display_label || d.class_label)}
                            </span>
                            <span className="det-conf">{formatConfidence(d.confidence)}</span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="muted small">
                      No categories were detected at the current confidence threshold. That
                      doesn’t mean nothing was there — small or hidden items are easy to miss.
                      The scene is still saved and searchable by title and tags.
                    </p>
                  )}
                </>
              ) : null}

              {(status === 'failed' || status === 'skipped') && (
                <p className="muted small" style={{ marginTop: 16 }}>
                  Your photo is safely saved
                  {scene.data.processing_error_code
                    ? ` (error: ${scene.data.processing_error_code})`
                    : ''}
                  . You can run detection again.
                </p>
              )}

              <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 24 }}>
                <Link
                  to={`/memories/${scene.data.id}${selectedDet ? `?detection=${selectedDet}` : ''}`}
                  className="btn btn-primary"
                >
                  Open in Memories <ArrowRight size={16} />
                </Link>
                {(status === 'failed' || status === 'skipped') && (
                  <button
                    type="button"
                    className="btn btn-ghost"
                    onClick={() => retry.mutate()}
                    disabled={retry.isPending}
                  >
                    <RotateCcw size={15} /> {retry.isPending ? 'Queueing…' : 'Retry detection'}
                  </button>
                )}
                <button type="button" className="btn btn-ghost" onClick={resetAll} disabled={busy}>
                  <Camera size={15} /> Capture another
                </button>
              </div>
            </>
          ) : (
            <form onSubmit={(e) => void submit(e)}>
              <h2 className="section-title" style={{ marginBottom: 18 }}>
                Scene details
              </h2>
              <label className="field">
                <span className="field-label">Title</span>
                <input
                  className="input"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="e.g. Desk before leaving"
                  maxLength={200}
                />
              </label>
              <label className="field">
                <span className="field-label">Note</span>
                <textarea
                  className="textarea"
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  placeholder="Anything future-you should know about this scene"
                />
              </label>
              <label className="field">
                <span className="field-label">Tags</span>
                <input
                  className="input"
                  value={tagsInput}
                  onChange={(e) => setTagsInput(e.target.value)}
                  placeholder="desk, travel, kitchen"
                />
                <span className="field-hint">Comma-separated. Optional — detection does the heavy lifting.</span>
              </label>

              {phase === 'uploading' ? (
                <ol className="stage-list" aria-live="polite">
                  {stages.map((stage, i) => (
                    <li key={stage.label} className={`stage-item ${stage.state}`}>
                      <span className="stage-dot" aria-hidden="true">
                        {stage.state === 'done' ? <Check size={14} /> : i + 1}
                      </span>
                      {stage.label}
                    </li>
                  ))}
                </ol>
              ) : null}

              <button
                type="submit"
                className="btn btn-primary btn-lg"
                style={{ width: '100%', marginTop: 8 }}
                disabled={!file || busy || cameraOpen}
              >
                {phase === 'uploading' ? <Loader2 size={18} /> : <ScanEye size={18} />}
                {phase === 'uploading' ? 'Saving locally…' : 'Remember this scene'}
              </button>
              {!file ? (
                <p className="field-hint" style={{ textAlign: 'center' }}>
                  Add a photo first — cancelling before you save leaves nothing behind.
                </p>
              ) : (
                <p className="field-hint" style={{ textAlign: 'center' }}>
                  {file.name} · {formatBytes(file.size)}
                </p>
              )}
            </form>
          )}
        </div>
      </div>
    </>
  );
}
