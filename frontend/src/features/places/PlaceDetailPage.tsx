import { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { deletePlace, getPlace, sceneThumbnailUrl, updatePlace } from '../../lib/api';
import { formatDateTime, plural, prettyLabel } from '../../lib/format';
import type { ChangeEvent } from '../../lib/types';
import Logo from '../../components/Logo';
import './places.css';

const CHANGE_LABEL: Record<ChangeEvent['kind'], string> = {
  appeared: 'Appeared',
  not_detected_since: 'Not detected since',
  returned: 'Detected again',
};

/** /places/:id — latest scene, presence, category-level change feed, suggestions. */
export default function PlaceDetailPage() {
  const { id = '' } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [renaming, setRenaming] = useState(false);
  const [newName, setNewName] = useState('');
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const place = useQuery({
    queryKey: ['place', id],
    queryFn: () => getPlace(id),
    enabled: id.length > 0,
    retry: false,
  });

  const rename = useMutation({
    mutationFn: (name: string) => updatePlace(id, { name }),
    onSuccess: (updated) => {
      queryClient.setQueryData(['place', id], (prev: object | undefined) =>
        prev ? { ...prev, ...updated } : prev,
      );
      void queryClient.invalidateQueries({ queryKey: ['places'] });
      setRenaming(false);
      setActionError(null);
    },
    onError: (err) =>
      setActionError(err instanceof Error ? err.message : 'Could not rename this place.'),
  });

  const remove = useMutation({
    mutationFn: () => deletePlace(id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['places'] });
      navigate('/places');
    },
    onError: (err) =>
      setActionError(err instanceof Error ? err.message : 'Could not delete this place.'),
  });

  if (place.isLoading) {
    return (
      <main className="wa-places">
        <Link className="wa-places__back" to="/places">← Back to Places</Link>
        <p className="wa-places__muted" aria-live="polite" style={{ marginTop: 18 }}>Loading place…</p>
        <div className="wa-places__skeleton" aria-hidden="true" />
      </main>
    );
  }

  if (place.isError || !place.data) {
    return (
      <main className="wa-places">
        <Link className="wa-places__back" to="/places">← Back to Places</Link>
        <div className="wa-places__notice wa-places__notice--error" role="alert" style={{ marginTop: 18 }}>
          <h1>Couldn’t load this place</h1>
          <p>
            {place.error instanceof Error
              ? place.error.message
              : 'The local WHEREABOUTS service could not be reached.'}
          </p>
          <button type="button" className="wa-places__btn" onClick={() => void place.refetch()}>
            Try again
          </button>
        </div>
      </main>
    );
  }

  const data = place.data;
  const latest = data.latest_scene;
  const maxPresence = Math.max(1, ...data.presence.map((e) => e.scene_count));

  return (
    <main className="wa-places">
      <Link className="wa-places__back" to="/places">← Back to Places</Link>
      <header className="wa-pl-hero">
        <p className="wa-pl-eyebrow">📍 Place</p>
        <h1>
          {data.icon ? <span aria-hidden="true">{data.icon} </span> : null}
          {data.name}
        </h1>
        <p className="wa-places__lede">
        {data.scene_count} {plural(data.scene_count, 'scene')} assigned
        {data.last_scene_at ? ` · last scene ${formatDateTime(data.last_scene_at)}` : ''}. Everything
        below describes categories detected in those saved scenes — not the live state of this spot,
        and not individual physical items.
        </p>
        <div className="wa-pl-stats" aria-hidden="true">
          <span className="wa-pl-stat"><strong>{data.scene_count}</strong> {plural(data.scene_count, 'scene')}</span>
          <span className="wa-pl-stat"><strong>{data.presence.length}</strong> categories detected here</span>
          <span className="wa-pl-stat"><strong>{data.changes.length}</strong> changes tracked</span>
        </div>
      </header>

      {actionError ? (
        <div className="wa-places__notice wa-places__notice--error" role="alert">{actionError}</div>
      ) : null}

      <div className="wa-places__layout">
        <div>
          <section className="wa-places__panel" aria-label="Latest scene">
            <h2>Latest scene</h2>
            {latest ? (
              <>
                <div className="wa-pl-polaroid">
                  <Link to={`/memories/${encodeURIComponent(latest.id)}`}>
                    <img
                      className="wa-places__thumb"
                      src={sceneThumbnailUrl(latest.id)}
                      alt={`Thumbnail of ${latest.title || 'latest scene'} at ${data.name}`}
                      loading="lazy"
                    />
                  </Link>
                  <span className="wa-pl-stamp" aria-hidden="true">Found</span>
                  <p className="wa-pl-caption">
                    {latest.title || 'untitled scene'} — as it was, {formatDateTime(latest.captured_at || latest.created_at)}
                  </p>
                </div>
                <p style={{ margin: '12px 0 4px' }}>
                  <Link to={`/memories/${encodeURIComponent(latest.id)}`}>
                    <strong>{latest.title || 'Untitled scene'}</strong>
                  </Link>
                  {latest.media_type === 'video' ? ' · video' : ''}
                </p>
                <p className="wa-places__muted" style={{ margin: 0 }}>
                  {formatDateTime(latest.captured_at || latest.created_at)} · {latest.detection_count}{' '}
                  {plural(latest.detection_count, 'detection')}
                  {latest.top_labels.length > 0
                    ? ` · detected: ${latest.top_labels.map(prettyLabel).join(', ')}`
                    : ''}
                </p>
              </>
            ) : (
              <div className="wa-places__empty" style={{ padding: '28px 20px' }}>
                <Logo variant="mark" size={52} animated />
                <p>
                No scenes assigned yet. Capture a scene and pick this place, or assign an existing
                scene from its detail page.
                </p>
                <p className="wa-pl-slogan">WHEREABOUTS — <span>Your world, remembered.</span></p>
              </div>
            )}
            <div className="wa-places__actions">
              <Link className="wa-places__btn" to="/capture">Capture a scene here</Link>
            </div>
          </section>

          <section className="wa-places__panel" aria-label="Change feed">
            <h2>Changes over time <span className="wa-pl-hand" aria-hidden="true">stamped as they happened</span></h2>
            <p className="wa-pl-caveat">
              ⚠️ Category-level only: “not detected since” means later scenes of this place didn’t
              detect that category — it does not prove an item was removed, and a category
              reappearing does not prove it is the same physical item.
            </p>
            {data.changes.length === 0 ? (
              <p className="wa-places__muted">
                No changes recorded yet. Capture this place again and changes between scenes will
                show up here.
              </p>
            ) : (
              <ul className="wa-places__list wa-pl-timeline">
                {data.changes.map((change, i) => (
                  <li key={`${change.label}-${change.at}-${i}`} className="wa-places__row" data-kind={change.kind} style={{ animationDelay: `${i * 70}ms` }}>
                    <span>
                      <span className="wa-places__change-kind">{CHANGE_LABEL[change.kind]}</span>
                      {': '}
                      <Link to={`/memories/${encodeURIComponent(change.scene_id)}`}>
                        {prettyLabel(change.label)}
                      </Link>
                      <br />
                      <span className="wa-places__muted">{change.caveat}</span>
                    </span>
                    <span className="wa-places__row-sub">{formatDateTime(change.at)}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>

        <div>
          <section className="wa-places__panel" aria-label="Usually detected here">
            <h2>Field notes — detected here</h2>
            {data.presence.length === 0 ? (
              <p className="wa-places__muted">Nothing detected in this place’s scenes yet.</p>
            ) : (
              <ul className="wa-places__list">
                {data.presence.map((entry, i) => (
                  <li key={entry.label} className="wa-places__row" style={{ animationDelay: `${i * 60}ms` }}>
                    <span>
                      <Link to={`/memories?q=${encodeURIComponent(entry.label)}`}>
                        {prettyLabel(entry.label)}
                      </Link>
                      <br />
                      <span className="wa-places__muted">
                        in {entry.scene_count} {plural(entry.scene_count, 'scene')} ·{' '}
                        {entry.total_detections} {plural(entry.total_detections, 'detection')}
                      </span>
                      <span className="wa-pl-presence-bar" aria-hidden="true">
                        <span style={{ width: `${Math.round((entry.scene_count / maxPresence) * 100)}%` }} />
                      </span>
                    </span>
                    <span className="wa-places__row-sub">
                      last {formatDateTime(entry.last_seen_at)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>

          {data.suggestions.length > 0 ? (
            <section className="wa-places__panel" aria-label="Suggestions">
              <h2>Worth a look</h2>
              <ul className="wa-places__list">
                {data.suggestions.map((suggestion, i) => (
                  <li key={`${suggestion.kind}-${suggestion.label}-${i}`} className="wa-places__row">
                    <span>
                      {suggestion.message}
                      {suggestion.last_seen_at ? (
                        <>
                          <br />
                          <span className="wa-places__muted">
                            Last detected {formatDateTime(suggestion.last_seen_at)}
                          </span>
                        </>
                      ) : null}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          ) : null}

          <section className="wa-places__panel" aria-label="Manage this place">
            <h2>Manage</h2>
            {renaming ? (
              <form
                className="wa-places__form"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (newName.trim()) rename.mutate(newName.trim());
                }}
              >
                <div className="wa-places__field">
                  <label htmlFor="wa-place-rename">Place name</label>
                  <input
                    id="wa-place-rename"
                    value={newName}
                    onChange={(e) => setNewName(e.target.value)}
                    maxLength={120}
                    autoFocus
                  />
                </div>
                <button type="submit" className="wa-places__btn" disabled={!newName.trim() || rename.isPending}>
                  {rename.isPending ? 'Saving…' : 'Save name'}
                </button>
                <button
                  type="button"
                  className="wa-places__btn wa-places__btn--ghost"
                  onClick={() => setRenaming(false)}
                >
                  Cancel
                </button>
              </form>
            ) : confirmDelete ? (
              <>
                <p>
                  Delete “{data.name}”? Its scenes are kept — they just lose this place assignment.
                </p>
                <div className="wa-places__actions">
                  <button
                    type="button"
                    className="wa-places__btn wa-places__btn--danger"
                    disabled={remove.isPending}
                    onClick={() => remove.mutate()}
                  >
                    {remove.isPending ? 'Deleting…' : 'Delete place'}
                  </button>
                  <button
                    type="button"
                    className="wa-places__btn wa-places__btn--ghost"
                    onClick={() => setConfirmDelete(false)}
                  >
                    Keep place
                  </button>
                </div>
              </>
            ) : (
              <div className="wa-places__actions" style={{ marginTop: 0 }}>
                <button
                  type="button"
                  className="wa-places__btn wa-places__btn--ghost"
                  onClick={() => {
                    setNewName(data.name);
                    setRenaming(true);
                  }}
                >
                  Rename
                </button>
                <button
                  type="button"
                  className="wa-places__btn wa-places__btn--ghost"
                  onClick={() => setConfirmDelete(true)}
                >
                  Delete place
                </button>
              </div>
            )}
          </section>
        </div>
      </div>
    </main>
  );
}
