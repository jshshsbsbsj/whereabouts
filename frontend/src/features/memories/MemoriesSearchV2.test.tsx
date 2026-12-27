/**
 * V2 free-text search rendering: match_kind badges, honest match_reason,
 * and video timestamp chips deep-linking to detail ?t=<ms>.
 */
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '../../lib/api';
import type { SearchResult } from '../../lib/types';
import { makeDetection, makeScene, makeSystemInfo } from '../../test/fixtures';
import MemoriesPage from './MemoriesPage';

vi.mock('../../lib/api', () => ({
  getSystemInfo: vi.fn(),
  listScenes: vi.fn(),
  searchScenes: vi.fn(),
  sceneThumbnailUrl: (id: string) => `/api/v1/scenes/${encodeURIComponent(id)}/thumbnail`,
}));

const mocked = vi.mocked(api);

beforeEach(() => {
  vi.clearAllMocks();
  mocked.getSystemInfo.mockResolvedValue(makeSystemInfo());
  mocked.listScenes.mockResolvedValue({ items: [], total: 0 });
});

describe('MemoriesPage v2 search results', () => {
  it('shows a Semantic badge, honest reason, and score for a free-text hit', async () => {
    const result: SearchResult = {
      query: 'blue notebook',
      resolved_category: null,
      supported: false,
      total: 1,
      items: [
        {
          scene: makeScene({ place_name: 'Desk', place_id: 'place-1' }),
          detection: makeDetection({ class_label: 'book', confidence: 0.71 }),
          match_reason: 'Visually similar to “blue notebook” — not proof it is the same item.',
          match_kind: 'semantic',
          score: 0.82,
          timestamp_ms: null,
        },
      ],
    };
    mocked.searchScenes.mockResolvedValue(result);

    render(
      <MemoryRouter initialEntries={['/memories?q=blue%20notebook']}>
        <MemoriesPage />
      </MemoryRouter>,
    );

    expect(await screen.findByText('Semantic')).toBeInTheDocument();
    expect(screen.getByText(/Visually similar to “blue notebook”/)).toBeInTheDocument();
    expect(screen.getByText('similarity score 0.82')).toBeInTheDocument();
    expect(screen.getByText(/not one of the supported detection categories/)).toBeInTheDocument();
    expect(screen.getByText(/matches below come from free-text similarity/)).toBeInTheDocument();
  });

  it('shows an Open-vocab badge and a timestamp chip linking to ?t=<ms> for video hits', async () => {
    const result: SearchResult = {
      query: 'cat on the sofa',
      resolved_category: 'cat',
      supported: true,
      total: 1,
      items: [
        {
          scene: makeScene({
            id: 'vid-1',
            title: 'Living room pan',
            media_type: 'video',
            duration_ms: 30000,
            frame_count: 12,
          }),
          detection: makeDetection({
            id: 'det-cat',
            scene_id: 'vid-1',
            class_label: 'cat',
            frame_timestamp_ms: 4000,
          }),
          match_reason: 'Open-vocabulary model looked for “cat on the sofa” and found a cat.',
          match_kind: 'open_vocab',
          score: 0.64,
          timestamp_ms: 4000,
        },
      ],
    };
    mocked.searchScenes.mockResolvedValue(result);

    render(
      <MemoryRouter initialEntries={['/memories?q=cat%20on%20the%20sofa']}>
        <MemoriesPage />
      </MemoryRouter>,
    );

    expect(await screen.findByText('Open-vocab')).toBeInTheDocument();
    expect(screen.getByText(/0:04 in the video/)).toBeInTheDocument();
    const card = screen.getByRole('link', { name: /Living room pan/ });
    expect(card.getAttribute('href')).toContain('/memories/vid-1?');
    expect(card.getAttribute('href')).toContain('t=4000');
    expect(card.getAttribute('href')).toContain('detection=det-cat');
  });

  it('shows a Category badge for plain category hits', async () => {
    mocked.searchScenes.mockResolvedValue({
      query: 'backpack',
      resolved_category: 'backpack',
      supported: true,
      total: 1,
      items: [
        {
          scene: makeScene(),
          detection: makeDetection(),
          match_reason: 'Detected backpack in this scene',
          match_kind: 'category',
          score: null,
          timestamp_ms: null,
        },
      ],
    });

    render(
      <MemoryRouter initialEntries={['/memories?q=backpack']}>
        <MemoriesPage />
      </MemoryRouter>,
    );

    expect(await screen.findByText('Category')).toBeInTheDocument();
    expect(screen.queryByText(/similarity score/)).not.toBeInTheDocument();
  });
});
