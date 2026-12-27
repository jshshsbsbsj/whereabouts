import { useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { createPlace, listPlaces, listScenes, sceneThumbnailUrl } from '../../lib/api';
import { formatDateTime, plural, prettyLabel } from '../../lib/format';
import { MapPin, Plus } from 'lucide-react';
import type { CSSProperties } from 'react';
import Logo from '../../components/Logo';
import './places.css';

/** /places — grid of place cards + create a place. */
export default function PlacesPage() {
  const queryClient = useQueryClient();
  const [name, setName] = useState('');
  const [createError, setCreateError] = useState<string | null>(null);

  const places = useQuery({ queryKey: ['places'], queryFn: () => listPlaces(), retry: false });

  // Atlas collage: each place card is built from the user's actual scene
  // photos. Guarded so a missing scenes client degrades to paper cards.
  let scenesAvailable = true;
  try {
    scenesAvailable = typeof listScenes === 'function' && typeof sceneThumbnailUrl === 'function';
  } catch {
    scenesAvailable = false;
  }
  const scenes = useQuery({
    queryKey: ['scenes', 'places-atlas'],
    queryFn: () => listScenes({ limit: 100, offset: 0, sort: 'recent' }),
    enabled: scenesAvailable,
    retry: false,
  });
  const photosByPlace = new Map<string, { ids: string[]; labels: string[] }>();
  for (const scene of scenes.data?.items ?? []) {
    if (!scene.place_id) continue;
    const entry = photosByPlace.get(scene.place_id) ?? { ids: [], labels: [] };
    if (entry.ids.length < 2) entry.ids.push(scene.id);
    if (entry.labels.length === 0 && scene.top_labels?.length) entry.labels = scene.top_labels.slice(0, 3);
    photosByPlace.set(scene.place_id, entry);
  }

  const create = useMutation({
    mutationFn: (placeName: string) => createPlace({ name: placeName }),
    onSuccess: () => {
      setName('');
      setCreateError(null);
      void queryClient.invalidateQueries({ queryKey: ['places'] });
    },
    onError: (err) => {
      setCreateError(err instanceof Error ? err.message : 'Could not create that place.');
    },
  });

  const onCreate = (e: FormEvent) => {
    e.preventDefault();
    const trimmed = name.trim();
    if (trimmed) create.mutate(trimmed);
  };

  const items = places.data?.items ?? [];

  return (
    <main className="wa-places">
      <header className="wa-pl-hero">
        <p className="wa-pl-eyebrow">✦ Places</p>
        <h1>Your <span className="wa-pl-title-grad">places,</span> mapped by memory.</h1>
        <svg className="wa-pl-underline" viewBox="0 0 340 10" aria-hidden="true"><path d="M4 7 C 90 2, 240 2, 336 6" /></svg>
        <p className="wa-places__lede">
        A place is a spot you photograph again and again — your desk, the kitchen counter, the
        shelf by the door. Grouping scenes by place shows what categories were detected there
        over time. It tracks categories in saved scenes, not individual physical items.
        </p>
        <div className="wa-pl-stats" aria-hidden="true">
          <span className="wa-pl-stat"><strong>{items.length}</strong> {plural(items.length, 'place')}</span>
          <span className="wa-pl-stat"><strong>{items.reduce((n, p) => n + p.scene_count, 0)}</strong> scenes pinned</span>
          <span className="wa-pl-hand">every spot tells a story →</span>
        </div>
      </header>

      <section className="wa-places__panel" aria-label="Create a place">
        <h2>✨ New place</h2>
        <form className="wa-places__form" onSubmit={onCreate}>
          <div className="wa-places__field">
            <label htmlFor="wa-place-name">Place name</label>
            <input
              id="wa-place-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Desk, Kitchen counter, Hallway shelf"
              maxLength={120}
              autoComplete="off"
            />
          </div>
          <button type="submit" className="wa-places__btn" disabled={!name.trim() || create.isPending}>
            <Plus size={16} aria-hidden="true" /> {create.isPending ? 'Creating…' : 'Create place'}
          </button>
        </form>
        {createError ? (
          <p className="wa-places__notice wa-places__notice--error" role="alert" style={{ marginTop: 14 }}>
            {createError}
          </p>
        ) : null}
      </section>

      {places.isLoading ? (
        <div className="wa-places__grid" aria-label="Loading places">
          {[0, 1, 2].map((i) => (
            <div key={i} className="wa-places__skeleton" aria-hidden="true" />
          ))}
        </div>
      ) : places.isError ? (
        <div className="wa-places__notice wa-places__notice--error" role="alert">
          <h2>Couldn’t load places</h2>
          <p>
            {places.error instanceof Error
              ? places.error.message
              : 'The local WHEREABOUTS service could not be reached.'}
          </p>
          <button type="button" className="wa-places__btn" onClick={() => void places.refetch()}>
            Try again
          </button>
        </div>
      ) : items.length === 0 ? (
        <div className="wa-places__empty">
          <Logo variant="mark" size={72} animated />
          <h2>No places yet</h2>
          <p>
            Create your first place above, then assign scenes to it when you capture — or from a
            scene’s detail page.
          </p>
          <Link className="wa-places__btn" to="/capture">
            Capture a scene
          </Link>
          <p className="wa-pl-slogan">WHEREABOUTS — <span>Your world, remembered.</span></p>
        </div>
      ) : (
        <div className="wa-pl-atlas">
          <svg className="wa-pl-thread" viewBox="0 0 1000 600" preserveAspectRatio="none" aria-hidden="true">
            <path className="wa-pl-thread-draw" d="M-20 90 C 180 10, 320 190, 520 110 S 860 30, 1020 130" />
            <path d="M-20 90 C 180 10, 320 190, 520 110 S 860 30, 1020 130" />
            <path d="M60 620 C 260 470, 430 590, 640 500 S 920 420, 1030 520" opacity="0.55" />
          </svg>
          <div className="wa-places__grid">
          {items.map((place, i) => {
            const photos = photosByPlace.get(place.id);
            const front = photos?.ids[0];
            const back = photos?.ids[1];
            return (
            <Link key={place.id} className="wa-places__card" style={{ '--i': i } as CSSProperties} to={`/places/${encodeURIComponent(place.id)}`}>
              <span className="wa-pl-collage" aria-hidden="true">
                {back ? (
                  <img className="wa-pl-photo wa-pl-photo--back" src={sceneThumbnailUrl(back)} alt="" loading="lazy" />
                ) : null}
                {front ? (
                  <img className="wa-pl-photo wa-pl-photo--front" src={sceneThumbnailUrl(front)} alt="" loading="lazy" />
                ) : (
                  <span className="wa-pl-photo wa-pl-photo--front wa-pl-photo--empty">no photo yet — pin the first one</span>
                )}
                <span className="wa-pl-pin">{place.icon ? <span>{place.icon}</span> : <MapPin size={19} />}</span>
                {place.last_scene_at ? <span className="wa-pl-stamp">Last seen</span> : null}
              </span>
              <span className="wa-places__card-name">{place.name}</span>
              <span className="wa-pl-count">{place.scene_count} {plural(place.scene_count, 'scene')}</span>
              <span className="wa-places__card-sub">
                {place.last_scene_at
                  ? `Last scene ${formatDateTime(place.last_scene_at)}`
                  : 'No scenes assigned yet'}
              </span>
              {photos && photos.labels.length > 0 ? (
                <span className="wa-pl-objects" aria-hidden="true">
                  {photos.labels.map((label) => (
                    <span key={label} className="wa-pl-object">📍 {prettyLabel(label)}</span>
                  ))}
                </span>
              ) : (
                <span className="wa-pl-card-note">waiting for its first memory…</span>
              )}
            </Link>
            );
          })}
          </div>
        </div>
      )}
    </main>
  );
}
