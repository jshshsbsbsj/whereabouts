import { useEffect } from 'react';
import { Link, NavLink, Route, Routes, useLocation } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  Aperture,
  BarChart3,
  Camera,
  GitCompareArrows,
  Images,
  LayoutDashboard,
  Settings as SettingsIcon,
  ShieldCheck,
} from 'lucide-react';
import { getSettings } from '../lib/api';
import OverviewPage from '../features/overview/OverviewPage';
import CapturePage from '../features/capture/CapturePage';
// BatchA-6 pages (default exports, agreed names/paths):
import MemoriesPage from '../features/memories/MemoriesPage';
import SceneDetailPage from '../features/detail/SceneDetailPage';
import ComparePage from '../features/compare/ComparePage';
import InsightsPage from '../features/insights/InsightsPage';
import SettingsPage from '../features/settings/SettingsPage';

const NAV = [
  { to: '/', label: 'Overview', icon: LayoutDashboard, end: true },
  { to: '/capture', label: 'Capture', icon: Camera, end: false },
  { to: '/memories', label: 'Memories', icon: Images, end: false },
  { to: '/compare', label: 'Compare', icon: GitCompareArrows, end: false },
  { to: '/insights', label: 'Insights', icon: BarChart3, end: false },
  { to: '/settings', label: 'Settings', icon: SettingsIcon, end: false },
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

  return (
    <div className="shell">
      <aside className="rail">
        <Link to="/" className="brand" aria-label="WHEREABOUTS overview">
          <span className="brand-mark">
            <Aperture size={21} />
          </span>
          <span>
            <span className="brand-name">WHEREABOUTS</span>
            <br />
            <span className="brand-sub">Memory Observatory</span>
          </span>
        </Link>
        <nav aria-label="Primary">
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
        </nav>
        <div className="rail-foot">
          <p>
            <ShieldCheck size={15} aria-hidden="true" />
            <span>Local only. Your scenes never leave this computer — no cloud, no telemetry.</span>
          </p>
        </div>
      </aside>
      <main className="main">
        <div className="main-inner" key={location.pathname}>
          <Routes>
            <Route path="/" element={<OverviewPage />} />
            <Route path="/capture" element={<CapturePage />} />
            <Route path="/memories" element={<MemoriesPage />} />
            <Route path="/memories/:id" element={<SceneDetailPage />} />
            <Route path="/compare" element={<ComparePage />} />
            <Route path="/insights" element={<InsightsPage />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route
              path="*"
              element={
                <div className="empty-state" style={{ marginTop: 40 }}>
                  <h3>Nothing remembered here</h3>
                  <p>That page doesn’t exist in your observatory.</p>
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
    </div>
  );
}
