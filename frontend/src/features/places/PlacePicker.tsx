import { useState, type CSSProperties } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { createPlace, listPlaces } from '../../lib/api';
import './places.css';

interface Props {
  /** Selected place id, or null for "no place". */
  value: string | null;
  onChange: (placeId: string | null) => void;
  id?: string;
  label?: string;
  disabled?: boolean;
}

/**
 * Pick an existing place or create one inline. Places are optional:
 * loading/error states never block saving a scene without a place.
 */
export default function PlacePicker({
  value,
  onChange,
  id = 'wa-place-picker',
  label = 'Place (optional)',
  disabled = false,
}: Props) {
  const queryClient = useQueryClient();
  const [creating, setCreating] = useState(false);
  const [newName, setNewName] = useState('');
  const [createError, setCreateError] = useState<string | null>(null);

  // Guarded so a missing places client degrades to "no place" instead of crashing.
  let placesAvailable = true;
  try {
    placesAvailable = typeof listPlaces === 'function';
  } catch {
    placesAvailable = false;
  }
  const places = useQuery({
    queryKey: ['places'],
    queryFn: () => listPlaces(),
    enabled: placesAvailable,
    retry: false,
  });

  const create = useMutation({
    mutationFn: (name: string) => createPlace({ name }),
    onSuccess: (place) => {
      queryClient.setQueryData(['places'], (prev: { items: typeof place[] } | undefined) =>
        prev ? { items: [...prev.items, place] } : { items: [place] },
      );
      void queryClient.invalidateQueries({ queryKey: ['places'] });
      onChange(place.id);
      setCreating(false);
      setNewName('');
      setCreateError(null);
    },
    onError: (err) => {
      setCreateError(err instanceof Error ? err.message : 'Could not create that place.');
    },
  });

  const items = places.data?.items ?? [];

  return (
    <div className="wa-place-picker">
      <label className="wa-place-picker__label" htmlFor={id}>
        {label}
      </label>
      {items.length > 0 ? (
        <div className="wa-pl-chips" role="group" aria-label={`${label} quick pick`}>
          <button
            type="button"
            className="wa-pl-chip"
            style={{ '--i': 0 } as CSSProperties}
            aria-pressed={value === null}
            disabled={disabled}
            onClick={() => onChange(null)}
          >
            ✦ No place
          </button>
          {items.map((place, i) => (
            <button
              key={place.id}
              type="button"
              className="wa-pl-chip"
              style={{ '--i': i + 1 } as CSSProperties}
              aria-pressed={value === place.id}
              disabled={disabled}
              onClick={() => onChange(place.id)}
            >
              📍 {place.name}
            </button>
          ))}
        </div>
      ) : null}
      <select
        id={id}
        value={value ?? ''}
        disabled={disabled || places.isLoading}
        onChange={(e) => onChange(e.target.value || null)}
      >
        <option value="">{places.isLoading ? 'Loading places…' : 'No place'}</option>
        {items.map((place) => (
          <option key={place.id} value={place.id}>
            {place.name}
          </option>
        ))}
        {/* Keep a current assignment visible even if the list failed to load. */}
        {value && !items.some((p) => p.id === value) ? (
          <option value={value}>Current place</option>
        ) : null}
      </select>

      {places.isError ? (
        <p className="wa-place-picker__error" role="status">
          Places couldn’t be loaded — you can still save without a place and assign one later.
        </p>
      ) : null}

      {creating ? (
        <div className="wa-place-picker__create">
          <input
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            placeholder="e.g. Kitchen counter"
            maxLength={120}
            aria-label="New place name"
            autoFocus
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                e.preventDefault();
                if (newName.trim()) create.mutate(newName.trim());
              }
            }}
          />
          <button
            type="button"
            className="wa-place-picker__btn"
            disabled={!newName.trim() || create.isPending}
            onClick={() => create.mutate(newName.trim())}
          >
            {create.isPending ? 'Creating…' : 'Create place'}
          </button>
          <button
            type="button"
            className="wa-place-picker__btn wa-place-picker__btn--ghost"
            disabled={create.isPending}
            onClick={() => {
              setCreating(false);
              setCreateError(null);
            }}
          >
            Cancel
          </button>
        </div>
      ) : (
        <div>
          <button
            type="button"
            className="wa-place-picker__btn wa-place-picker__btn--ghost"
            disabled={disabled || !placesAvailable}
            onClick={() => setCreating(true)}
          >
            + New place
          </button>
        </div>
      )}
      {createError ? (
        <p className="wa-place-picker__error" role="alert">
          {createError}
        </p>
      ) : null}
      <p className="wa-place-picker__hint">
        Places group scenes of the same spot — a desk, a shelf, the hallway — so you can see what
        was detected there over time.
      </p>
    </div>
  );
}
