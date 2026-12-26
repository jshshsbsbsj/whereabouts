import { Link } from 'react-router-dom';
import { sceneThumbnailUrl } from '../lib/api';
import { formatDate, plural, prettyLabel } from '../lib/format';
import type { SceneSummary } from '../lib/types';
import StatusPill from './StatusPill';

export default function SceneCard({ scene }: { scene: SceneSummary }) {
  return (
    <Link to={`/memories/${scene.id}`} className="card scene-card">
      <div className="scene-card-thumb">
        <img src={sceneThumbnailUrl(scene.id)} alt="" loading="lazy" />
        <StatusPill status={scene.status} />
      </div>
      <div className="scene-card-body">
        <p className="scene-card-title">{scene.title.trim() || 'Untitled scene'}</p>
        <p className="scene-card-meta">
          {formatDate(scene.captured_at)} · {scene.detection_count}{' '}
          {plural(scene.detection_count, 'thing')} detected
          {scene.is_demo ? ' · Demo' : ''}
        </p>
        {scene.top_labels.length > 0 ? (
          <div className="chip-row">
            {scene.top_labels.slice(0, 3).map((label) => (
              <span key={label} className="chip chip-neutral">
                {prettyLabel(label)}
              </span>
            ))}
          </div>
        ) : null}
      </div>
    </Link>
  );
}
