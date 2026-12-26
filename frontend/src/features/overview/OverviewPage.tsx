import { useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertTriangle,
  ArrowRight,
  Camera,
  Cpu,
  Download,
  HardDrive,
  Images,
  Loader2,
  Search,
  ShieldCheck,
  Sparkles,
  Upload,
} from 'lucide-react';
import {
  ApiError,
  getInsightsSummary,
  getModelStatus,
  installModel,
  listScenes,
} from '../../lib/api';
import { formatBytes, plural, prettyLabel } from '../../lib/format';
import SceneCard from '../../components/SceneCard';
import StatusPill from '../../components/StatusPill';
import EmptyState from '../../components/EmptyState';
import Skeleton, { SceneCardSkeleton } from '../../components/Skeleton';
import { useToast } from '../../components/Toast';

export default function OverviewPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { toast } = useToast();
  const [query, setQuery] = useState('');

  const insights = useQuery({ queryKey: ['insights'], queryFn: getInsightsSummary });
  const model = useQuery({ queryKey: ['model-status'], queryFn: getModelStatus });
  const recent = useQuery({
    queryKey: ['scenes', 'recent'],
    queryFn: () => listScenes({ limit: 6, sort: 'recent' }),
  });

  const install = useMutation({
    mutationFn: installModel,
    onSuccess: (status) => {
      queryClient.setQueryData(['model-status'], status);
      toast(
        status.state === 'ready'
          ? 'Detection model installed and ready.'
          : `Model state: ${status.state}.`,
      );
    },
    onError: (err) => {
      toast(
        err instanceof ApiError ? err.message : 'Model download failed. Check your connection and try again.',
        'error',
      );
    },
  });

  const onSearch = (e: FormEvent) => {
    e.preventDefault();
    const q = query.trim();
    navigate(q ? `/memories?q=${encodeURIComponent(q)}` : '/memories');
  };

  const backendDown = insights.isError && model.isError && recent.isError;
  const topCategories = insights.data?.top_categories ?? [];
  const scenes = recent.data?.items ?? [];

  return (
    <>
      <section className="hero">
        <p className="eyebrow">Memory Observatory</p>
        <h1 className="hero-title">
          Your visual <em>memory.</em>
        </h1>
        <p className="lede">
          Photograph a desk, a shelf, a room before you leave — WHEREABOUTS detects what’s
          there on this computer, remembers the scene, and lets you ask later where something
          was last detected in a saved scene.
        </p>
        <div className="hero-actions">
          <Link to="/capture" className="btn btn-primary btn-lg">
            <Camera size={18} /> Capture a scene
          </Link>
          <Link to="/capture?mode=import" className="btn btn-ghost btn-lg">
            <Upload size={18} /> Import a photo
          </Link>
        </div>

        <form className="search-prompt" onSubmit={onSearch} role="search">
          <Search size={19} aria-hidden="true" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Where did I last see my backpack, laptop, book…?"
            aria-label="Search your memories"
          />
          <button type="submit" className="btn btn-accent">
            Search <ArrowRight size={16} />
          </button>
        </form>
      </section>

      {backendDown ? (
        <div className="alert alert-error" role="alert" style={{ marginTop: 30 }}>
          <AlertTriangle size={18} />
          <span>
            Couldn’t reach the local WHEREABOUTS service. Start the backend on
            127.0.0.1:8000, then refresh — your saved scenes are stored locally and are not lost.
          </span>
        </div>
      ) : null}

      <section className="status-band" aria-label="System status">
        <div className="card status-tile">
          <span className="tile-label"><Cpu size={14} /> Detection model</span>
          {model.isLoading ? (
            <Skeleton height={26} width="60%" />
          ) : model.data ? (
            <>
              <StatusPill status={model.data.state} />
              <span className="tile-note">
                {model.data.name}
                {model.data.detail ? ` — ${model.data.detail}` : ''}
              </span>
              {model.data.state === 'not_installed' ? (
                <button
                  type="button"
                  className="btn btn-accent btn-sm"
                  onClick={() => install.mutate()}
                  disabled={install.isPending}
                >
                  {install.isPending ? <Loader2 size={15} /> : <Download size={15} />}
                  {install.isPending
                    ? 'Downloading…'
                    : `Install model (${model.data.download_size_mb} MB)`}
                </button>
              ) : null}
              {model.data.state === 'error' ? (
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={() => install.mutate()}
                  disabled={install.isPending}
                >
                  <Download size={15} /> Retry install
                </button>
              ) : null}
            </>
          ) : (
            <span className="tile-note">Status unavailable — backend unreachable.</span>
          )}
        </div>

        <div className="card status-tile">
          <span className="tile-label"><Images size={14} /> Remembered</span>
          {insights.isLoading ? (
            <Skeleton height={26} width="50%" />
          ) : insights.data ? (
            <>
              <span className="tile-value">
                {insights.data.total_scenes} {plural(insights.data.total_scenes, 'scene')}
              </span>
              <span className="tile-note">
                {insights.data.total_detections} detections · {insights.data.scenes_this_week}{' '}
                this week
                {insights.data.pending_jobs > 0
                  ? ` · ${insights.data.pending_jobs} processing`
                  : ''}
              </span>
            </>
          ) : (
            <span className="tile-note">Counts unavailable.</span>
          )}
        </div>

        <div className="card status-tile">
          <span className="tile-label"><HardDrive size={14} /> Local storage</span>
          {insights.isLoading ? (
            <Skeleton height={26} width="50%" />
          ) : insights.data ? (
            <>
              <span className="tile-value">{formatBytes(insights.data.storage.total_bytes)}</span>
              <span className="tile-note">
                Library {formatBytes(insights.data.storage.library_bytes)} · thumbnails{' '}
                {formatBytes(insights.data.storage.thumbnails_bytes)}
              </span>
            </>
          ) : (
            <span className="tile-note">Storage unavailable.</span>
          )}
        </div>

        <div className="card status-tile">
          <span className="tile-label"><ShieldCheck size={14} /> Private by design</span>
          <span className="tile-value">Local only</span>
          <span className="tile-note">
            Detection runs on this CPU. No cloud, no account, no telemetry, no facial recognition.
          </span>
        </div>
      </section>

      {topCategories.length > 0 ? (
        <>
          <div className="section-head">
            <h2 className="section-title">Detected lately</h2>
            <Link to="/insights" className="small">
              All insights <ArrowRight size={13} style={{ verticalAlign: -2 }} />
            </Link>
          </div>
          <div className="chip-row">
            {topCategories.slice(0, 12).map(({ label, count }) => (
              <Link
                key={label}
                className="chip"
                to={`/memories?q=${encodeURIComponent(label)}`}
              >
                <Sparkles size={13} /> {prettyLabel(label)} · {count}
              </Link>
            ))}
          </div>
        </>
      ) : null}

      <div className="section-head">
        <h2 className="section-title">Recently remembered</h2>
        {scenes.length > 0 ? (
          <Link to="/memories" className="small">
            Browse all memories <ArrowRight size={13} style={{ verticalAlign: -2 }} />
          </Link>
        ) : null}
      </div>

      {recent.isLoading ? (
        <div className="scene-grid" aria-label="Loading recent scenes">
          {[0, 1, 2].map((i) => (
            <SceneCardSkeleton key={i} />
          ))}
        </div>
      ) : scenes.length > 0 ? (
        <div className="scene-grid">
          {scenes.map((scene) => (
            <SceneCard key={scene.id} scene={scene} />
          ))}
        </div>
      ) : (
        <EmptyState
          title="No scenes remembered yet"
          message="Capture your first space — a desk, a kitchen counter, the shelf by the door — and WHEREABOUTS will remember what was detected there."
          actions={
            <>
              <Link to="/capture" className="btn btn-primary">
                <Camera size={16} /> Capture your first scene
              </Link>
              <Link to="/capture?mode=import" className="btn btn-ghost">
                <Upload size={16} /> Import a photo
              </Link>
            </>
          }
        />
      )}
    </>
  );
}
