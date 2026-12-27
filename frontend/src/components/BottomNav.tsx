import { NavLink } from 'react-router-dom';
import { Camera, Images, LayoutDashboard, MapPin, Settings as SettingsIcon } from 'lucide-react';

/**
 * Mobile bottom navigation (<=720px): thumb-reachable, Capture raised and
 * prominent in the centre — remembering a scene is one tap from anywhere.
 */
const ITEMS = [
  { to: '/', label: 'Overview', icon: LayoutDashboard, end: true },
  { to: '/memories', label: 'Memories', icon: Images, end: false },
  { to: '/capture', label: 'Capture', icon: Camera, end: false, center: true },
  { to: '/places', label: 'Places', icon: MapPin, end: false },
  { to: '/settings', label: 'Settings', icon: SettingsIcon, end: false },
] as const;

export default function BottomNav() {
  return (
    <nav className="bottom-nav" aria-label="Mobile">
      {ITEMS.map(({ to, label, icon: Icon, end, ...rest }) => {
        const center = 'center' in rest && rest.center;
        return (
          <NavLink
            key={to}
            to={to}
            end={end}
            aria-label={label}
            className={({ isActive }) =>
              `bottom-nav-item${center ? ' bottom-nav-capture' : ''}${isActive ? ' active' : ''}`
            }
          >
            <span className="bottom-nav-icon">
              <Icon size={center ? 24 : 21} aria-hidden="true" strokeWidth={center ? 2.2 : 2} />
            </span>
            <span className="bottom-nav-label">{label}</span>
          </NavLink>
        );
      })}
    </nav>
  );
}
