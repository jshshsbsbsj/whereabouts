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
  sceneVideoUrl,
} from '../../lib/api';
import PlacePicker from '../places/PlacePicker';
import Logo from '../../components/Logo';
import './capture.css';
import { formatTimestampMs } from '../video/videoHelpers';

function videoUrlFor(id: string): string {
  try {
    return sceneVideoUrl(id);
  } catch {
    return `/api/v1/scenes/${encodeURIComponent(id)}/video`;
  }
}
import { formatBytes, formatConfidence, prettyLabel } from '../../lib/format';
import DetectionOverlay from '../../components/DetectionOverlay';
import StatusPill from '../../components/StatusPill';
import { useToast } from '../../components/Toast';

const ACCEPTED_IMAGES = ['image/jpeg', 'image/png', 'image/webp'];
const ACCEPTED_VIDEOS = ['video/mp4', 'video/webm', 'video/quicktime'];
const MAX_IMAGE_BYTES = 25 * 1024 * 1024;
const MAX_VIDEO_BYTES = 200 * 1024 * 1024;
const MAX_VIDEO_SECONDS = 10 * 60;

function isVideoFile(file: File): boolean {
  return ACCEPTED_VIDEOS.includes(file.type) || /\.(mp4|webm|mov)$/i.test(file.name);
}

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
  const [placeId, setPlaceId] = useState<string | null>(null);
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
    const video = isVideoFile(candidate);
    if (!video && !ACCEPTED_IMAGES.includes(candidate.type)) {
      setError(
        'That file type isn’t supported. Please choose a JPEG, PNG, or WebP photo, or an MP4, WebM, or MOV video.',
      );
      return;
    }
    const limit = video ? MAX_VIDEO_BYTES : MAX_IMAGE_BYTES;
    if (candidate.size > limit) {
      setError(
        `That ${video ? 'video' : 'photo'} is ${formatBytes(candidate.size)} — the limit is ${video ? '200 MB' : '25 MB'}.`,
      );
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
        placeId,
      });
      setSavedId(created.id);
      setPhase('saved');
      void queryClient.invalidateQueries({ queryKey: ['scenes'] });
      void queryClient.invalidateQueries({ queryKey: ['insights'] });
      void queryClient.invalidateQueries({ queryKey: ['places'] });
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

  const fileIsVideo = file !== null && isVideoFile(file);
  const savedIsVideo = scene.data?.media_type === 'video' || fileIsVideo;
  const status = scene.data?.status;
  const busy = phase === 'uploading' || status === 'pending' || status === 'processing';
  const detections = [...(scene.data?.detections ?? [])]
    .filter((d) => !d.is_hidden)
    .sort((a, b) => b.confidence - a.confidence);

  const stages: { label: string; state: 'done' | 'active' | 'todo' | 'failed' }[] = [
    {
      label: savedIsVideo ? 'Saving video locally' : 'Saving photo locally',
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
          ? savedIsVideo
            ? 'Sampling frames and detecting objects on this computer…'
            : 'Detecting objects on this computer…'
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
    <div className="wa-capture">
      <header className="wa-cap-hero">
        <p className="eyebrow">✦ Capture</p>
        <h1 className="page-title">
          {importMode ? <>Import a <span className="wa-cap-title-grad">scene.</span></> : <>Remember <span className="wa-cap-title-grad">this space.</span></>}
        </h1>
        <svg className="wa-cap-underline" viewBox="0 0 340 10" aria-hidden="true"><path d="M4 7 C 90 2, 240 2, 336 6" /></svg>
        <p className="lede">
          One intentional photo or short video at a time. Detection runs locally on this
          computer — videos are sampled into keyframes, not tracked frame by frame — and nothing
          is saved until you choose “Remember this scene”.
        </p>
        <div className="wa-cap-slogan">
          <Logo variant="mark" size={34} animated />
          <span>WHEREABOUTS — Your world, remembered.</span>
        </div>
        <div className="wa-cap-pills" aria-hidden="true">
          <span className="wa-cap-pill">⚡ One tap</span>
          <span className="wa-cap-pill">🔒 100% on-device</span>
          <span className="wa-cap-pill">🎬 Photo + video</span>
          <span className="wa-cap-pill">👁️ Local detection</span>
          <span className="wa-cap-hand">never wonder again ↘</span>
        </div>
      </header>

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
                {scene.data.media_type !== 'video' && (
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
                )}
              </div>
              {scene.data.media_type === 'video' ? (
                <div className="wa-cap-stage">
                  <video
                    className="preview-img"
                    controls
                    preload="metadata"
                    src={videoUrlFor(scene.data.id)}
                    aria-label={`Saved video: ${scene.data.title.trim() || 'untitled scene'}`}
                  />
                  <p className="small muted" style={{ marginTop: 12 }}>
                    Detection ran on sampled keyframes
                    {scene.data.frame_count ? ` (${scene.data.frame_count} frames)` : ''}. Open
                    this scene in Memories to see boxes synced to playback and jump to each
                    detection’s timestamp.
                  </p>
                </div>
              ) : view === 'overlay' ? (
                <div className="wa-cap-stage">
                <span className="wa-cap-stamp" aria-hidden="true">Found</span>
                <DetectionOverlay
                  src={sceneImageUrl(scene.data.id, 'normalized')}
                  alt={scene.data.title.trim() || 'Saved scene'}
                  detections={scene.data.detections}
                  selectedId={selectedDet}
                  onSelect={setSelectedDet}
                />
                </div>
              ) : (
                <div className="wa-cap-stage">
                <span className="wa-cap-stamp" aria-hidden="true">Found</span>
                <img
                  className="preview-img"
                  src={sceneImageUrl(scene.data.id, 'annotated')}
                  alt={`Annotated ${scene.data.title.trim() || 'saved scene'} with detection boxes`}
                />
                </div>
              )}
              <p className="wa-cap-caption" aria-hidden="true">stamped into your atlas — <span className="wa-cap-hand">found &amp; remembered</span></p>
              <p className="small muted" style={{ marginTop: 12 }}>
                Boxes show where categories were detected in this saved scene, at capture time.
              </p>
            </div>
          ) : previewUrl ? (
            <div className="preview-wrap">
              {file ? (
                <span className="wa-cap-filechip">{fileIsVideo ? '🎬' : '📸'} {file.name} · {formatBytes(file.size)}</span>
              ) : null}
              {busy ? <div className="wa-cap-scan" aria-hidden="true" /> : null}
              <span className="wa-cap-corner wa-cap-corner--tl" aria-hidden="true" />
              <span className="wa-cap-corner wa-cap-corner--tr" aria-hidden="true" />
              <span className="wa-cap-corner wa-cap-corner--bl" aria-hidden="true" />
              <span className="wa-cap-corner wa-cap-corner--br" aria-hidden="true" />
              {fileIsVideo ? (
                <video
                  className="preview-img"
                  controls
                  preload="metadata"
                  src={previewUrl}
                  aria-label="Video to remember"
                  onLoadedMetadata={(e) => {
                    const duration = e.currentTarget.duration;
                    if (Number.isFinite(duration) && duration > MAX_VIDEO_SECONDS) {
                      setError(
                        `That video is about ${Math.round(duration / 60)} minutes — the limit is 10 minutes. Trim it and try again; nothing was saved.`,
                      );
                      resetAll();
                    }
                  }}
                />
              ) : (
                <img className="preview-img" src={previewUrl} alt="Scene to remember" />
              )}
              <p className="wa-cap-caption" aria-hidden="true">
                {busy ? <span className="wa-cap-hand">remembering this moment…</span> : fileIsVideo ? 'a moving memory, pinned' : 'pinned to your atlas'}
              </p>
              {phase !== 'saved' ? (
                <div className="preview-actions">
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    onClick={() => fileInputRef.current?.click()}
                    disabled={busy}
                  >
                    <ImagePlus size={15} /> Choose a different {fileIsVideo ? 'video' : 'photo'}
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
              <span className="wa-cap-corner wa-cap-corner--tl" aria-hidden="true" />
              <span className="wa-cap-corner wa-cap-corner--tr" aria-hidden="true" />
              <span className="wa-cap-corner wa-cap-corner--bl" aria-hidden="true" />
              <span className="wa-cap-corner wa-cap-corner--br" aria-hidden="true" />
              <div className="empty-icon" aria-hidden="true">
                <ScanEye size={28} />
              </div>
              <h3>Drop a photo or video here</h3>
              <p>
                JPEG, PNG, or WebP up to 25 MB — or MP4, WebM, or MOV video up to 200 MB and
                10 minutes. Everything stays on this computer; location metadata is stripped
                from saved photos.
              </p>
              <div className="dropzone-actions">
                <button
                  type="button"
                  className="btn btn-primary wa-cap-big"
                  onClick={() => fileInputRef.current?.click()}
                >
                  <Upload size={16} /> Choose a photo or video
                </button>
                <button
                  type="button"
                  className="btn btn-ghost"
                  onClick={() => void startCamera()}
                  disabled={cameraStarting}
                >
                  {cameraStarting ? <Loader2 size={16} className="spin" /> : <Camera size={16} />}
                  {cameraStarting ? 'Opening camera…' : 'Use camera'}
                </button>
              </div>
            </div>
          )}

          <input
            ref={fileInputRef}
            type="file"
            accept="image/jpeg,image/png,image/webp,video/mp4,video/webm,video/quicktime,.mov"
            onChange={onPick}
            hidden
            aria-label="Choose a photo or video to remember"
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
                  <li key={stage.label} className={`stage-item ${stage.state}`} style={{ animationDelay: `${i * 90}ms` }}>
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
                      {detections.map((d, di) => (
                        <li key={d.id}>
                          <button
                            type="button"
                            className={`detection-row${selectedDet === d.id ? ' selected' : ''}`}
                            style={{ animationDelay: `${di * 70}ms` }}
                            aria-pressed={selectedDet === d.id}
                            onClick={() => {
                              setSelectedDet(selectedDet === d.id ? null : d.id);
                              setView('overlay');
                            }}
                          >
                            <span className="det-label">
                              {prettyLabel(d.display_label || d.class_label)}
                            </span>
                            <span className="det-conf">
                              {d.frame_timestamp_ms != null
                                ? `at ${formatTimestampMs(d.frame_timestamp_ms)} · `
                                : ''}
                              {formatConfidence(d.confidence)}
                            </span>
                            <span className="wa-cap-confbar" aria-hidden="true">
                              <span style={{ width: `${Math.round(d.confidence * 100)}%` }} />
                            </span>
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
                  Your {savedIsVideo ? 'video' : 'photo'} is safely saved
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
              <div className="field">
                <PlacePicker value={placeId} onChange={setPlaceId} disabled={busy} />
              </div>

              {phase === 'uploading' ? (
                <ol className="stage-list" aria-live="polite">
                  {stages.map((stage, i) => (
                    <li key={stage.label} className={`stage-item ${stage.state}`} style={{ animationDelay: `${i * 90}ms` }}>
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
                className={`btn btn-primary btn-lg${file && !busy ? ' wa-cap-submit--ready' : ''}`}
                style={{ width: '100%', marginTop: 8 }}
                disabled={!file || busy || cameraOpen}
              >
                {phase === 'uploading' ? <Loader2 size={18} className="spin" /> : <ScanEye size={18} />}
                {phase === 'uploading' ? 'Saving locally…' : 'Remember this scene'}
              </button>
              {!file ? (
                <p className="field-hint" style={{ textAlign: 'center' }}>
                  Add a photo or video first — cancelling before you save leaves nothing behind.
                </p>
              ) : (
                <p className="field-hint" style={{ textAlign: 'center' }}>
                  {file.name} · {formatBytes(file.size)}
                  {fileIsVideo
                    ? ' · uploading to the local service can take a while for large videos; detection then samples keyframes on this computer.'
                    : ''}
                </p>
              )}
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
