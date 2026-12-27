import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Link, NavLink, Route, Routes, useLocation } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  BarChart3,
  Camera,
  GitCompareArrows,
  Images,
  LayoutDashboard,
  MapPin,
  Settings as SettingsIcon,
  ShieldCheck,
} from 'lucide-react';
import { getSettings } from '../lib/api';
import BottomNav from '../components/BottomNav';
import Logo from '../components/Logo';
import OverviewPage from '../features/overview/OverviewPage';
import CapturePage from '../features/capture/CapturePage';
import MemoriesPage from '../features/memories/MemoriesPage';
import SceneDetailPage from '../features/detail/SceneDetailPage';
import ComparePage from '../features/compare/ComparePage';
import InsightsPage from '../features/insights/InsightsPage';
import SettingsPage from '../features/settings/SettingsPage';
import PlacesPage from '../features/places/PlacesPage';
import PlaceDetailPage from '../features/places/PlaceDetailPage';

const NAV = [
  { to: '/', label: 'Overview', icon: LayoutDashboard, end: true },
  { to: '/memories', label: 'Memories', icon: Images, end: false },
  { to: '/places', label: 'Places', icon: MapPin, end: false },
  { to: '/compare', label: 'Compare', icon: GitCompareArrows, end: false },
  { to: '/insights', label: 'Insights', icon: BarChart3, end: false },
];

export default function App() {
  const location = useLocation();
  const settings = useQuery({
    queryKey: ['settings'],
    queryFn: getSettings,
    retry: false,
    staleTime: 60_000,
  });

  // App-level reduced-motion setting complements the OS media query.
  useEffect(() => {
    const root = document.documentElement;
    if (settings.data?.reduced_motion) {
      root.setAttribute('data-reduced-motion', 'true');
    } else {
      root.removeAttribute('data-reduced-motion');
    }
  }, [settings.data?.reduced_motion]);

  useEffect(() => {
    window.scrollTo({ top: 0 });
  }, [location.pathname]);

  // Sliding nav indicator: measure the active rail link and glide the
  // aurora pill to it (transform/height only, spring easing in CSS).
  const navRef = useRef<HTMLElement | null>(null);
  const [indicator, setIndicator] = useState<{ top: number; height: number } | null>(null);
  const [indicatorReady, setIndicatorReady] = useState(false);

  useLayoutEffect(() => {
    const nav = navRef.current;
    if (!nav) return;
    const measure = () => {
      const active = nav.querySelector<HTMLElement>('.nav-link.active');
      if (!active) {
        setIndicator(null);
        return;
      }
      setIndicator({ top: active.offsetTop, height: active.offsetHeight });
    };
    measure();
    // Enable the glide only after first paint, so the pill doesn't
    // slide in from the top of the rail on initial load.
    const readyTimer = window.setTimeout(() => setIndicatorReady(true), 650);
    const observer = new ResizeObserver(measure);
    observer.observe(nav);
    window.addEventListener('resize', measure);
    return () => {
      window.clearTimeout(readyTimer);
      observer.disconnect();
      window.removeEventListener('resize', measure);
    };
  }, [location.pathname]);

  return (
    <div className="shell">
      <a className="skip-link" href="#main-content">
        Skip to content
      </a>

      {/* Ambient atlas: contour rings + a dashed red-thread route. */}
      <div className="ambient" aria-hidden="true">
        <div className="ambient-contours" />
        <div className="ambient-contours ambient-contours-bl" />
        <svg
          className="ambient-thread"
          viewBox="0 0 1440 190"
          preserveAspectRatio="none"
          focusable="false"
        >
          <path
            d="M-20 150 C 240 40, 420 190, 680 96 S 1180 10, 1460 84"
            fill="none"
            stroke="#d9231f"
            strokeWidth="2.2"
            strokeLinecap="round"
          />
          <circle cx="680" cy="96" r="5" fill="#d9231f" />
          <circle cx="1180" cy="42" r="4" fill="#132338" />
        </svg>
      </div>

      {/* Mobile top bar (<=720px): logo lockup + local-only assurance. */}
      <header className="topbar">
        <Link to="/" className="brand" aria-label="WHEREABOUTS home">
          <Logo variant="lockup" size={38} />
        </Link>
        <span className="local-pill">
          <ShieldCheck size={13} aria-hidden="true" />
          Local only
        </span>
      </header>

      <aside className="rail">
        <Link to="/" className="brand" aria-label="WHEREABOUTS overview">
          <Logo variant="lockup" size={52} tone="cream" />
        </Link>

        <nav aria-label="Primary" className="rail-nav" ref={navRef}>
          <div
            className={`nav-indicator${indicatorReady ? ' nav-indicator-ready' : ''}`}
            aria-hidden="true"
            style={
              indicator
                ? {
                    opacity: 1,
                    height: indicator.height,
                    transform: `translateY(${indicator.top}px)`,
                  }
                : undefined
            }
          />
          <NavLink
            to="/capture"
            className={({ isActive }) => `rail-capture shine${isActive ? ' active' : ''}`}
            aria-label="Capture"
          >
            <Camera size={20} aria-hidden="true" />
            <span>Capture a scene</span>
          </NavLink>
          <p className="nav-group-label" aria-hidden="true">
            Memory atlas
          </p>
          {NAV.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}
              aria-label={label}
              title={label}
            >
              <Icon size={19} aria-hidden="true" />
              <span>{label}</span>
            </NavLink>
          ))}
          <div className="rail-spacer" />
          <NavLink
            to="/settings"
            className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}
            aria-label="Settings"
            title="Settings"
          >
            <SettingsIcon size={19} aria-hidden="true" />
            <span>Settings</span>
          </NavLink>
        </nav>
        <div className="rail-foot">
          <p>
            <ShieldCheck size={15} aria-hidden="true" />
            <span>Local only. Your scenes never leave this computer — no cloud, no telemetry.</span>
          </p>
        </div>
      </aside>

      <main className="main" id="main-content">
        <div className="main-inner" key={location.pathname}>
          <Routes>
            <Route path="/" element={<OverviewPage />} />
            <Route path="/capture" element={<CapturePage />} />
            <Route path="/memories" element={<MemoriesPage />} />
            <Route path="/memories/:id" element={<SceneDetailPage />} />
            <Route path="/places" element={<PlacesPage />} />
            <Route path="/places/:id" element={<PlaceDetailPage />} />
            <Route path="/compare" element={<ComparePage />} />
            <Route path="/insights" element={<InsightsPage />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route
              path="*"
              element={
                <div className="empty-state" style={{ marginTop: 40 }}>
                  <h3>Nothing remembered here</h3>
                  <p>That page isn’t pinned in your atlas.</p>
                  <div className="empty-actions">
                    <Link to="/" className="btn btn-primary">
                      Back to overview
                    </Link>
                  </div>
                </div>
              }
            />
          </Routes>
        </div>
      </main>

      <BottomNav />
    </div>
  );
}
