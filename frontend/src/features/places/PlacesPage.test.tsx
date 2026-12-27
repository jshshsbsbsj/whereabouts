/**
 * V2 places pages: grid + create, detail presence/change feed/suggestions,
 * and honest empty/error states. API mocked at the lib/api boundary.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import type { ReactElement } from 'react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '../../lib/api';
import type { Place, PlaceDetail } from '../../lib/types';
import { makeScene } from '../../test/fixtures';
import PlaceDetailPage from './PlaceDetailPage';
import PlacesPage from './PlacesPage';

vi.mock('../../lib/api', () => ({
  listPlaces: vi.fn(),
  createPlace: vi.fn(),
  getPlace: vi.fn(),
  updatePlace: vi.fn(),
  deletePlace: vi.fn(),
  sceneThumbnailUrl: (id: string) => `/api/v1/scenes/${encodeURIComponent(id)}/thumbnail`,
}));

const mocked = vi.mocked(api);

const desk: Place = {
  id: 'place-1',
  name: 'Desk',
  icon: null,
  color: null,
  scene_count: 3,
  last_scene_at: '2026-12-25T10:00:00Z',
  created_at: '2026-12-20T10:00:00Z',
};

function renderAt(path: string, element: ReactElement) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: 0 } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[path]}>{element}</MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  mocked.listPlaces.mockResolvedValue({ items: [desk] });
  mocked.createPlace.mockResolvedValue({ ...desk, id: 'place-2', name: 'Kitchen counter', scene_count: 0, last_scene_at: null });
});

describe('PlacesPage', () => {
  it('renders place cards linking to /places/:id with scene counts', async () => {
    renderAt('/places', <PlacesPage />);
    const card = await screen.findByRole('link', { name: /Desk/ });
    expect(card).toHaveAttribute('href', '/places/place-1');
    expect(screen.getByText('3 scenes')).toBeInTheDocument();
    expect(screen.getByText(/Last scene/)).toBeInTheDocument();
  });

  it('creates a place from the form', async () => {
    renderAt('/places', <PlacesPage />);
    await screen.findByRole('link', { name: /Desk/ });
    fireEvent.change(screen.getByLabelText('Place name'), { target: { value: 'Kitchen counter' } });
    fireEvent.click(screen.getByRole('button', { name: 'Create place' }));
    await waitFor(() => expect(mocked.createPlace).toHaveBeenCalledWith({ name: 'Kitchen counter' }));
  });

  it('shows the empty state when there are no places', async () => {
    mocked.listPlaces.mockResolvedValue({ items: [] });
    renderAt('/places', <PlacesPage />);
    expect(await screen.findByRole('heading', { name: 'No places yet' })).toBeInTheDocument();
  });

  it('shows a real error state when places cannot load', async () => {
    mocked.listPlaces.mockRejectedValue(new Error('Backend unreachable.'));
    renderAt('/places', <PlacesPage />);
    expect(await screen.findByRole('heading', { name: 'Couldn’t load places' })).toBeInTheDocument();
    expect(screen.getByText('Backend unreachable.')).toBeInTheDocument();
  });
});

describe('PlaceDetailPage', () => {
  it('shows latest scene, presence, change feed with caveat, and suggestions', async () => {
    const detail: PlaceDetail = {
      ...desk,
      latest_scene: makeScene({ id: 'scene-9', title: 'Desk on Friday', place_id: 'place-1', place_name: 'Desk' }),
      presence: [
        { label: 'laptop', last_seen_at: '2026-12-25T10:00:00Z', scene_count: 3, total_detections: 3 },
        { label: 'cup', last_seen_at: '2026-12-24T10:00:00Z', scene_count: 2, total_detections: 4 },
      ],
      changes: [
        {
          label: 'backpack',
          kind: 'not_detected_since',
          at: '2026-12-25T10:00:00Z',
          scene_id: 'scene-9',
          caveat: 'Category-level only: not detected does not mean the item is gone.',
        },
      ],
      suggestions: [
        {
          kind: 'stale_category',
          label: 'cup',
          message: 'A cup has not been detected at Desk in the latest scene.',
          last_seen_at: '2026-12-24T10:00:00Z',
        },
      ],
    };
    mocked.getPlace.mockResolvedValue(detail);

    renderAt(
      '/places/place-1',
      <Routes>
        <Route path="/places/:id" element={<PlaceDetailPage />} />
      </Routes>,
    );

    expect(await screen.findByRole('heading', { name: 'Desk' })).toBeInTheDocument();
    expect(screen.getByText('Desk on Friday')).toBeInTheDocument();
    expect(screen.getByText('Laptop')).toBeInTheDocument();
    expect(screen.getByText(/Not detected since/)).toBeInTheDocument();
    expect(screen.getByText(/not detected does not mean the item is gone/)).toBeInTheDocument();
    expect(screen.getByText(/has not been detected at Desk/)).toBeInTheDocument();
    // Honest framing is on the page, not just in the API caveat.
    expect(screen.getByText(/not individual physical items/)).toBeInTheDocument();
  });
});
