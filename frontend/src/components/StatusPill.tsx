import type { ModelState, SceneStatus } from '../lib/types';

const LABELS: Record<SceneStatus | ModelState, string> = {
  pending: 'Waiting',
  processing: 'Looking…',
  completed: 'Remembered',
  failed: 'Failed',
  skipped: 'Skipped',
  ready: 'Model ready',
  not_installed: 'Model not installed',
  loading: 'Model loading',
  error: 'Model error',
};

export default function StatusPill({ status }: { status: SceneStatus | ModelState }) {
  return (
    <span className={`status-pill status-${status}`}>
      <span className="dot" aria-hidden="true" />
      {LABELS[status]}
    </span>
  );
}
