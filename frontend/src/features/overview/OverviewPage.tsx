import { useEffect, useRef, useState, type FormEvent, type RefObject } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertTriangle,
  ArrowRight,
  Camera,
  Compass,
  Cpu,
  Download,
  HardDrive,
  Images,
  Loader2,
  MapPin,
  Search,
  ShieldCheck,
  Upload,
} from 'lucide-react';
import {
  ApiError,
  getInsightsSummary,
  getModelStatus,
  installModel,
  listScenes,
  sceneThumbnailUrl,
} from '../../lib/api';
import { formatBytes, formatDate, plural, prettyLabel } from '../../lib/format';
import Logo from '../../components/Logo';
import StatusPill from '../../components/StatusPill';
import Skeleton from '../../components/Skeleton';
import { useToast } from '../../components/Toast';
import './overview.css';

const SEARCH_EXAMPLES = ['blue notebook', 'my backpack', 'cat on the sofa', 'keys by the door'];
const PLACEHOLDERS = [
  'Search anything… e.g. keys',
  'Where did I last see my blue notebook…?',
  'Where was the cat on the sofa…?',
  'Where did I leave my charger…?',
  'Where is my red mug…?',
];

function reducedMotion(): boolean {
  return (
    window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ||
    document.documentElement.dataset.reducedMotion === 'true'
  );
}

/** Count-up when the value arrives / scrolls into view; instant under reduced motion. */
function useCountUp(
  target: number | undefined,
  ref?: RefObject<HTMLElement | null>,
  duration = 950,
): number {
  const [value, setValue] = useState(0);
  const startedFor = useRef<number | null>(null);

  useEffect(() => {
    if (target == null || !Number.isFinite(target)) return;
    if (reducedMotion() || target === 0) {
      setValue(target);
      return;
    }
    let raf = 0;
    let observer: IntersectionObserver | null = null;
    const run = () => {
      if (startedFor.current === target) return;
      startedFor.current = target;
      const start = performance.now();
      const tick = (now: number) => {
        const p = Math.min(1, (now - start) / duration);
        setValue(Math.round(target * (1 - Math.pow(1 - p, 4))));
        if (p < 1) raf = requestAnimationFrame(tick);
      };
      raf = requestAnimationFrame(tick);
    };
    const safety = window.setTimeout(run, duration + 700);
    const rect = ref?.current?.getBoundingClientRect();
    if (rect && rect.top < window.innerHeight && rect.bottom > 0) {
      run();
    } else if (ref?.current && 'IntersectionObserver' in window) {
      observer = new IntersectionObserver(
        (entries) => {
          if (entries.some((e) => e.isIntersecting)) {
            run();
            observer?.disconnect();
          }
        },
        { threshold: 0.35 },
      );
      observer.observe(ref.current);
    } else {
      run();
    }
    return () => {
      cancelAnimationFrame(raf);
      window.clearTimeout(safety);
      observer?.disconnect();
    };
  }, [target, duration, ref]);

  return target == null ? 0 : value;
}

function CountUp({ value, suffix }: { value: number; suffix?: string }) {
  const ref = useRef<HTMLSpanElement | null>(null);
  const shown = useCountUp(value, ref);
  return (
    <span ref={ref}>
      {shown.toLocaleString()}
      {suffix ? <small> {suffix}</small> : null}
    </span>
  );
}

/** Red thread weaving through the collage — dashed, draws itself in. */
function ThreadPath() {
  return (
    <svg className="wa-ov__thread" viewBox="0 0 520 460" aria-hidden="true" preserveAspectRatio="none">
      <path
        className="wa-ov__thread-line"
        fill="none"
        stroke="#d9231f"
        strokeWidth={3}
        strokeLinecap="round"
        strokeDasharray="8 7"
        d="M-10 90 C 90 20, 180 150, 265 105 S 430 40, 470 130 C 505 210, 390 250, 300 235 S 90 300, 70 380 C 58 430, 150 455, 250 440"
      />
      <circle className="wa-ov__thread-dot" cx="265" cy="105" r="5" />
      <circle className="wa-ov__thread-dot" cx="300" cy="235" r="5" />
      <circle className="wa-ov__thread-dot" cx="70" cy="380" r="5" />
    </svg>
  );
}

export default function OverviewPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { toast } = useToast();
  const [query, setQuery] = useState('');
  const [placeholderIdx, setPlaceholderIdx] = useState(0);

  useEffect(() => {
    if (reducedMotion()) return;
    const t = window.setInterval(
      () => setPlaceholderIdx((i) => (i + 1) % PLACEHOLDERS.length),
      2600,
    );
    return () => window.clearInterval(t);
  }, []);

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
  const storageShown = useCountUp(insights.data?.storage.total_bytes);
  const collage = scenes.slice(0, 3);
  const today = new Date().toLocaleDateString(undefined, {
    weekday: 'long', day: 'numeric', month: 'long',
  });

  return (
    <div className="wa-ov">
      <header className="wa-ov__masthead">
        <Logo variant="lockup" size={44} animated />
        <div className="wa-ov__vol" aria-hidden="true">
          <span>Memory Atlas — Vol. 01</span>
          <span className="wa-ov__vol-rule" />
          <span>Field Notes / Map / Timeline</span>
        </div>
        <Compass className="wa-ov__compass" size={34} strokeWidth={1.2} aria-hidden="true" />
      </header>

      <section className="wa-ov__hero">
        <div className="wa-ov__hero-copy">
          <p className="wa-ov__dateline">{today} · Home</p>
          <h1 className="wa-ov__title">
            Where did
            <br />
            I <em>leave</em> it?
            <MapPin className="wa-ov__title-pin" size={30} aria-hidden="true" />
            <svg className="wa-ov__underline" viewBox="0 0 320 14" aria-hidden="true" preserveAspectRatio="none">
              <path d="M4 10 C 90 3, 220 3, 316 8" pathLength={100} />
            </svg>
          </h1>
          <p className="wa-ov__slogan">Your world, remembered.</p>
          <p className="wa-ov__lede">
            A memory atlas for the things you love — and lose. Photograph or film a desk, a
            shelf, a room before you leave; <strong>WHEREABOUTS</strong> detects what’s there
            on this computer, pins it to the page, and lets you ask later, in your own words,
            where it was last seen.
          </p>
          <p className="wa-ov__hand-note" aria-hidden="true">Never wonder again. ↴</p>

          <form className="wa-ov__search" onSubmit={onSearch} role="search">
            <Search size={20} aria-hidden="true" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={PLACEHOLDERS[placeholderIdx]}
              aria-label="Search your memories in your own words"
            />
            <button type="submit" className="wa-ov__search-btn" aria-label="Search your memories">
              <MapPin size={20} aria-hidden="true" />
            </button>
          </form>
          <div className="wa-ov__examples" aria-label="Search examples">
            {SEARCH_EXAMPLES.map((example, i) => (
              <Link
                key={example}
                className="wa-ov__tag"
                style={{ ['--tilt' as string]: `${[-2, 1.5, -1, 2][i % 4]}deg`, animationDelay: `${0.35 + i * 0.07}s` }}
                to={`/memories?q=${encodeURIComponent(example)}`}
              >
                {example}
              </Link>
            ))}
          </div>

          <div className="wa-ov__actions">
            <Link to="/capture" className="wa-ov__cta">
              <Camera size={18} /> Capture a scene
            </Link>
            <Link to="/capture?mode=import" className="wa-ov__cta wa-ov__cta--ghost">
              <Upload size={18} /> Import photo / video
            </Link>
          </div>
          <p className="wa-ov__honest">
            Describe it your way, or name a category. Matches are stamped Category or Semantic
            (visually similar to your words) — none of them prove it is the same
            physical item.
          </p>
        </div>

        <div className="wa-ov__collage" aria-label="Your most recent remembered scenes">
          <ThreadPath />
          {recent.isLoading ? (
            <div className="wa-ov__polaroid wa-ov__polaroid--0 wa-ov__polaroid--loading">
              <Skeleton height={210} width="100%" />
              <span className="wa-ov__caption">developing…</span>
            </div>
          ) : collage.length > 0 ? (
            collage.map((scene, i) => (
              <Link
                key={scene.id}
                to={`/memories/${scene.id}`}
                className={`wa-ov__polaroid wa-ov__polaroid--${i}`}
                style={{ animationDelay: `${0.25 + i * 0.16}s` }}
              >
                <span className="wa-ov__tape" aria-hidden="true" />
                <span className="wa-ov__photo">
                  <img src={sceneThumbnailUrl(scene.id)} alt="" loading="lazy" />
                  {scene.top_labels[0] ? (
                    <span className="wa-ov__pin-chip">
                      <MapPin size={12} aria-hidden="true" /> {prettyLabel(scene.top_labels[0])}
                    </span>
                  ) : null}
                  {i === 0 ? <span className="wa-ov__stamp">Last seen</span> : null}
                </span>
                <span className="wa-ov__caption">
                  {scene.place_name || scene.title.trim() || 'somewhere at home'}
                  {' — '}
                  {formatDate(scene.captured_at)}
                </span>
              </Link>
            ))
          ) : (
            <div className="wa-ov__polaroid wa-ov__polaroid--0 wa-ov__polaroid--empty">
              <span className="wa-ov__tape" aria-hidden="true" />
              <span className="wa-ov__photo wa-ov__photo--empty">
                <Logo variant="mark" size={72} animated />
              </span>
              <span className="wa-ov__caption">your first memory goes here ♡</span>
            </div>
          )}
          <p className="wa-ov__collage-note" aria-hidden="true">
            dotted path = where you left it
          </p>
        </div>
      </section>

      <p className="wa-ov__quiet" aria-hidden="true">
        {insights.data
          ? `${insights.data.total_scenes} ${plural(insights.data.total_scenes, 'scene')} · ${insights.data.total_detections} things pinned · all on this device ♡`
          : 'Your world, remembered — all on this device ♡'}
      </p>

      {backendDown ? (
        <div className="wa-ov__alert" role="alert">
          <AlertTriangle size={18} />
          <span>
            Couldn’t reach the local WHEREABOUTS service. Start the backend on
            127.0.0.1:8000, then refresh — your saved scenes are stored locally and are not lost.
          </span>
        </div>
      ) : null}

      <section className="wa-ov__stats" aria-label="System status">
        <div className="wa-ov__stat">
          <span className="wa-ov__stat-label"><Cpu size={15} /> Detection model</span>
          {model.isLoading ? (
            <Skeleton height={34} width="60%" />
          ) : model.data ? (
            <>
              <span className="wa-ov__stat-value wa-ov__stat-value--pill">
                <StatusPill status={model.data.state} />
              </span>
              <span className="wa-ov__stat-note">
                {model.data.name}
                {model.data.detail ? ` — ${model.data.detail}` : ''}
              </span>
              {model.data.state === 'not_installed' ? (
                <button
                  type="button"
                  className="wa-ov__install"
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
                  className="wa-ov__install"
                  onClick={() => install.mutate()}
                  disabled={install.isPending}
                >
                  <Download size={15} /> Retry install
                </button>
              ) : null}
            </>
          ) : (
            <span className="wa-ov__stat-note">Status unavailable — backend unreachable.</span>
          )}
        </div>

        <div className="wa-ov__stat">
          <span className="wa-ov__stat-label"><Images size={15} /> Remembered</span>
          {insights.isLoading ? (
            <Skeleton height={34} width="50%" />
          ) : insights.data ? (
            <>
              <span className="wa-ov__stat-value">
                <CountUp
                  value={insights.data.total_scenes}
                  suffix={plural(insights.data.total_scenes, 'scene')}
                />
              </span>
              <span className="wa-ov__stat-note">
                <CountUp value={insights.data.total_detections} /> detections ·{' '}
                <CountUp value={insights.data.scenes_this_week} /> this week
                {insights.data.pending_jobs > 0
                  ? ` · ${insights.data.pending_jobs} processing`
                  : ''}
              </span>
            </>
          ) : (
            <span className="wa-ov__stat-note">Counts unavailable.</span>
          )}
        </div>

        <div className="wa-ov__stat">
          <span className="wa-ov__stat-label"><HardDrive size={15} /> Local storage</span>
          {insights.isLoading ? (
            <Skeleton height={34} width="50%" />
          ) : insights.data ? (
            <>
              <span className="wa-ov__stat-value">{formatBytes(storageShown)}</span>
              <span className="wa-ov__stat-note">
                Library {formatBytes(insights.data.storage.library_bytes)} · thumbnails{' '}
                {formatBytes(insights.data.storage.thumbnails_bytes)}
              </span>
            </>
          ) : (
            <span className="wa-ov__stat-note">Storage unavailable.</span>
          )}
        </div>

        <div className="wa-ov__stat">
          <span className="wa-ov__stat-label"><ShieldCheck size={15} /> Private by design</span>
          <span className="wa-ov__stat-value">Local only</span>
          <span className="wa-ov__stat-note">
            Detection runs on this CPU. No cloud, no account, no telemetry, no facial recognition.
          </span>
        </div>
      </section>

      {topCategories.length > 0 ? (
        <>
          <div className="wa-ov__head">
            <h2>
              <span className="wa-ov__head-no" aria-hidden="true">01</span> Detected lately
            </h2>
            <Link to="/insights">
              All insights <ArrowRight size={13} style={{ verticalAlign: -2 }} />
            </Link>
          </div>
          <div className="wa-ov__cats">
            {topCategories.slice(0, 12).map(({ label, count }, i) => (
              <Link
                key={label}
                className="wa-ov__fieldtag"
                style={{ ['--tilt' as string]: `${[-1.6, 1.2, -0.8, 1.8][i % 4]}deg`, animationDelay: `${i * 0.05}s` }}
                to={`/memories?q=${encodeURIComponent(label)}`}
              >
                <MapPin size={13} aria-hidden="true" /> {prettyLabel(label)} <b>×{count}</b>
              </Link>
            ))}
          </div>
        </>
      ) : null}

      <div className="wa-ov__head">
        <h2>
          <span className="wa-ov__head-no" aria-hidden="true">02</span> Recently remembered
        </h2>
        {scenes.length > 0 ? (
          <Link to="/memories">
            Browse the timeline <ArrowRight size={13} style={{ verticalAlign: -2 }} />
          </Link>
        ) : null}
      </div>

      {recent.isLoading ? (
        <div className="wa-ov__grid" aria-label="Loading recent scenes">
          {[0, 1, 2].map((i) => (
            <div key={i} className="wa-ov__card wa-ov__card--loading">
              <Skeleton height={170} width="100%" />
              <span className="wa-ov__caption">developing…</span>
            </div>
          ))}
        </div>
      ) : scenes.length > 0 ? (
        <div className="wa-ov__grid">
          {scenes.map((scene, i) => (
            <Link
              key={scene.id}
              to={`/memories/${scene.id}`}
              className="wa-ov__card"
              style={{ ['--tilt' as string]: `${[-1.4, 1, -0.7, 1.3, -1, 0.8][i % 6]}deg`, animationDelay: `${i * 0.08}s` }}
            >
              <span className="wa-ov__tape" aria-hidden="true" />
              <span className="wa-ov__photo">
                <img src={sceneThumbnailUrl(scene.id)} alt="" loading="lazy" />
                {i === 0 ? <span className="wa-ov__stamp">Last seen</span> : null}
                <span className="wa-ov__card-count">
                  {scene.detection_count} {plural(scene.detection_count, 'thing')} pinned
                </span>
              </span>
              <span className="wa-ov__card-title">
                {scene.title.trim() || scene.place_name || 'Untitled scene'}
              </span>
              <span className="wa-ov__caption">
                {scene.place_name ? `${scene.place_name} · ` : ''}
                {formatDate(scene.captured_at)}
                {scene.is_demo ? ' · demo' : ''}
                {scene.media_type === 'video' ? ' · video' : ''}
              </span>
              {scene.top_labels.length > 0 ? (
                <span className="wa-ov__card-labels">
                  {scene.top_labels.slice(0, 3).map((label) => (
                    <span key={label}>{prettyLabel(label)}</span>
                  ))}
                </span>
              ) : null}
            </Link>
          ))}
        </div>
      ) : (
        <div className="wa-ov__empty">
          <Logo variant="mark" size={76} animated />
          <h3>No scenes remembered yet</h3>
          <p className="wa-ov__empty-hand">the atlas is blank — let’s pin the first page ♡</p>
          <p>
            Capture your first space — a desk, a kitchen counter, the shelf by the door — and
            WHEREABOUTS will remember what was detected there.
          </p>
          <div className="wa-ov__actions">
            <Link to="/capture" className="wa-ov__cta">
              <Camera size={16} /> Capture your first scene
            </Link>
            <Link to="/capture?mode=import" className="wa-ov__cta wa-ov__cta--ghost">
              <Upload size={16} /> Import a photo
            </Link>
          </div>
        </div>
      )}

      <footer className="wa-ov__foot" aria-hidden="true">
        <span>Whereabouts — Brand &amp; Product System</span>
        <span className="wa-ov__foot-hand">Playful. Premium. Personal.</span>
      </footer>
    </div>
  );
}
