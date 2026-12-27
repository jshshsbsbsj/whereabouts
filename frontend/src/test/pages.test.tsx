/**
 * Page tests with the API mocked at the lib/api boundary — the same
 * seam every page imports from. Covers: Memories search (results / no-results
 * / unsupported category), Compare caveat visibility + a compare run,
 * Settings reduced-motion toggle, and App primary navigation.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import type { ReactElement } from 'react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../app/App';
import { ToastProvider } from '../components/Toast';
import ComparePage from '../features/compare/ComparePage';
import MemoriesPage from '../features/memories/MemoriesPage';
import SettingsPage from '../features/settings/SettingsPage';
import * as api from '../lib/api';
import type { CompareResult, SearchResult } from '../lib/types';
import {
  makeDetection,
  makeHealth,
  makeInsights,
  makeModelStatus,
  makeScene,
  makeSettings,
  makeSystemInfo,
} from './fixtures';

vi.mock('../lib/api', () => {
  class ApiError extends Error {
    readonly code: string;
    readonly status: number;
    constructor(status: number, code: string, message: string) {
      super(message);
      this.name = 'ApiError';
      this.status = status;
      this.code = code;
    }
  }
  return {
    ApiError,
    API_BASE: '/api/v1',
    getHealth: vi.fn(),
    getSystemInfo: vi.fn(),
    getModelStatus: vi.fn(),
    installModel: vi.fn(),
    createScene: vi.fn(),
    listScenes: vi.fn(),
    getScene: vi.fn(),
    updateScene: vi.fn(),
    deleteScene: vi.fn(),
    retryScene: vi.fn(),
    sceneImageUrl: (id: string, variant = 'normalized') =>
      `/api/v1/scenes/${encodeURIComponent(id)}/image?variant=${variant}`,
    sceneThumbnailUrl: (id: string) => `/api/v1/scenes/${encodeURIComponent(id)}/thumbnail`,
    searchScenes: vi.fn(),
    compareScenes: vi.fn(),
    updateDetection: vi.fn(),
    getInsightsSummary: vi.fn(),
    getSettings: vi.fn(),
    updateSettings: vi.fn(),
    exportBackup: vi.fn(),
    backupDownloadUrl: (filename: string) => `/api/v1/backup/download/${encodeURIComponent(filename)}`,
    restoreBackup: vi.fn(),
    cleanupCache: vi.fn(),
    deleteAllData: vi.fn(),
  };
});

const mocked = vi.mocked(api);

function renderAt(path: string, element: ReactElement) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: 0 } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[path]}>
        <ToastProvider>{element}</ToastProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  mocked.getSettings.mockResolvedValue(makeSettings());
  mocked.updateSettings.mockImplementation(async (patch) => makeSettings(patch));
  mocked.getHealth.mockResolvedValue(makeHealth());
  mocked.getModelStatus.mockResolvedValue(makeModelStatus());
  mocked.getSystemInfo.mockResolvedValue(makeSystemInfo());
  mocked.getInsightsSummary.mockResolvedValue(makeInsights());
  mocked.listScenes.mockResolvedValue({ items: [], total: 0 });
  mocked.searchScenes.mockResolvedValue({
    query: '',
    resolved_category: null,
    supported: true,
    items: [],
    total: 0,
  });
});

afterEach(() => {
  document.documentElement.removeAttribute('data-reduced-motion');
  delete document.documentElement.dataset.reducedMotion;
  window.localStorage.clear();
});

/* ------------------------------------------------------------------ */
/* Memories                                                            */
/* ------------------------------------------------------------------ */

describe('MemoriesPage search', () => {
  it('shows search results with "last detected in a saved scene" copy and a detection deep-link', async () => {
    const result: SearchResult = {
      query: 'backpack',
      resolved_category: 'backpack',
      supported: true,
      total: 1,
      items: [
        {
          scene: makeScene(),
          detection: makeDetection(),
          match_reason: 'Detected backpack in this scene',
        },
      ],
    };
    mocked.searchScenes.mockResolvedValue(result);

    renderAt('/memories?q=backpack', <MemoriesPage />);

    expect(await screen.findByText('Desk by the window')).toBeInTheDocument();
    expect(mocked.searchScenes).toHaveBeenCalledWith(
      expect.objectContaining({ q: 'backpack', limit: 24, offset: 0 }),
    );
    expect(screen.getByText(/backpack last detected in a saved scene/)).toBeInTheDocument();
    expect(screen.getByText(/87% confidence/)).toBeInTheDocument();
    expect(screen.getByText(/1 scene matching/)).toBeInTheDocument();
    const card = screen.getByRole('link', { name: /Desk by the window/ });
    expect(card).toHaveAttribute('href', '/memories/scene-1?detection=det-1');
  });

  it('shows the no-results state (not the empty-library state) for a search with no matches', async () => {
    mocked.searchScenes.mockResolvedValue({
      query: 'backpack',
      resolved_category: 'backpack',
      supported: true,
      items: [],
      total: 0,
    });

    renderAt('/memories?q=backpack', <MemoriesPage />);

    expect(await screen.findByRole('heading', { name: 'No matching scenes' })).toBeInTheDocument();
    expect(screen.getByText(/Nothing saved matches that search yet/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Clear search and filters' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'No memories yet' })).not.toBeInTheDocument();
  });

  it('warns when the query is not a supported detection category', async () => {
    mocked.searchScenes.mockResolvedValue({
      query: 'wallet',
      resolved_category: null,
      supported: false,
      items: [],
      total: 0,
    });

    renderAt('/memories?q=wallet', <MemoriesPage />);

    expect(
      await screen.findByText(/is not one of the supported detection categories/),
    ).toBeInTheDocument();
    expect(screen.getByText(/We still searched scene titles, notes and tags/)).toBeInTheDocument();
  });

  it('lists saved scenes when there is no query', async () => {
    mocked.listScenes.mockResolvedValue({ items: [makeScene()], total: 1 });

    renderAt('/memories', <MemoriesPage />);

    expect(await screen.findByText('Desk by the window')).toBeInTheDocument();
    expect(screen.getByText(/1 scene saved/)).toBeInTheDocument();
    expect(mocked.searchScenes).not.toHaveBeenCalled();
  });

  it('shows the empty-library state when nothing is saved and no search is active', async () => {
    renderAt('/memories', <MemoriesPage />);
    expect(await screen.findByRole('heading', { name: 'No memories yet' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Capture your first scene' })).toHaveAttribute(
      'href',
      '/capture',
    );
  });
});

/* ------------------------------------------------------------------ */
/* Compare                                                             */
/* ------------------------------------------------------------------ */

describe('ComparePage caveat', () => {
  const sceneA = makeScene({ id: 'scene-a', title: 'Desk before' });
  const sceneB = makeScene({ id: 'scene-b', title: 'Desk after' });

  it('shows the category-level caveat before any comparison runs', async () => {
    mocked.listScenes.mockResolvedValue({ items: [sceneB, sceneA], total: 2 });

    renderAt('/compare', <ComparePage />);

    const caveat = await screen.findByRole('note');
    expect(caveat).toHaveTextContent(/not detected.*does not mean an item is gone/);
    expect(caveat).toHaveTextContent(/do not prove it is the same physical item/);
    expect(screen.getByText(/category-level comparison of two photos/)).toBeInTheDocument();
  });

  it('keeps the caveat visible in the empty state (<2 scenes)', async () => {
    mocked.listScenes.mockResolvedValue({ items: [sceneA], total: 1 });

    renderAt('/compare', <ComparePage />);

    expect(
      await screen.findByRole('heading', { name: /You need at least two saved scenes/ }),
    ).toBeInTheDocument();
    expect(screen.getByRole('note')).toHaveTextContent(/does not mean an item is gone/);
  });

  it('runs a comparison and shows the API caveat plus per-category states', async () => {
    mocked.listScenes.mockResolvedValue({ items: [sceneB, sceneA], total: 2 });
    const result: CompareResult = {
      a: sceneA,
      b: sceneB,
      summary: 'One category was not detected in scene B.',
      caveat:
        'Category-level comparison only: not detected does not mean gone, and the same category does not prove the same physical item.',
      rows: [
        {
          label: 'backpack',
          count_a: 1,
          count_b: 0,
          delta: -1,
          state: 'not_detected_in_b',
          avg_confidence_a: 0.87,
          avg_confidence_b: null,
        },
        {
          label: 'cup',
          count_a: 1,
          count_b: 1,
          delta: 0,
          state: 'unchanged',
          avg_confidence_a: 0.9,
          avg_confidence_b: 0.88,
        },
      ],
    };
    mocked.compareScenes.mockResolvedValue(result);

    renderAt('/compare', <ComparePage />);

    const compareButton = await screen.findByRole('button', { name: 'Compare detections' });
    await waitFor(() => expect(compareButton).toBeEnabled());
    fireEvent.click(compareButton);

    // Defaults: A = older of the two listed, B = most recent.
    expect(mocked.compareScenes).toHaveBeenCalledWith('scene-a', 'scene-b');
    const results = await screen.findByRole('region', { name: 'Comparison results' });
    expect(within(results).getByRole('note')).toHaveTextContent(/Category-level comparison only/);
    expect(within(results).getByText('Not detected in B')).toBeInTheDocument();
    expect(within(results).getByText('Same count detected')).toBeInTheDocument();
    expect(within(results).getByText('One category was not detected in scene B.')).toBeInTheDocument();
  });
});

/* ------------------------------------------------------------------ */
/* Settings                                                            */
/* ------------------------------------------------------------------ */

describe('SettingsPage reduced motion', () => {
  it('reflects the saved setting and applies it to the document on load', async () => {
    mocked.getSettings.mockResolvedValue(makeSettings({ reduced_motion: true }));

    renderAt('/settings', <SettingsPage />);

    const toggle = await screen.findByRole('checkbox', { name: /Reduce motion/ });
    expect(toggle).toBeChecked();
    expect(document.documentElement.dataset.reducedMotion).toBe('true');
  });

  it('toggling on PATCHes {reduced_motion:true}, applies the attribute and confirms save', async () => {
    renderAt('/settings', <SettingsPage />);

    const toggle = await screen.findByRole('checkbox', { name: /Reduce motion/ });
    expect(toggle).not.toBeChecked();

    fireEvent.click(toggle);

    await waitFor(() =>
      expect(mocked.updateSettings).toHaveBeenCalledWith({ reduced_motion: true }),
    );
    expect(await screen.findByText('Settings saved on this device.')).toBeInTheDocument();
    expect(toggle).toBeChecked();
    expect(document.documentElement.dataset.reducedMotion).toBe('true');
    expect(window.localStorage.getItem('whereabouts-reduced-motion')).toBe('true');
  });

  it('rolls the toggle and attribute back if saving fails', async () => {
    mocked.updateSettings.mockRejectedValue(new Error('Backend unavailable.'));
    renderAt('/settings', <SettingsPage />);

    const toggle = await screen.findByRole('checkbox', { name: /Reduce motion/ });
    fireEvent.click(toggle);

    expect(await screen.findByRole('alert')).toHaveTextContent('Backend unavailable.');
    await waitFor(() => expect(toggle).not.toBeChecked());
    expect(document.documentElement.dataset.reducedMotion).toBe('false');
  });
});

/* ------------------------------------------------------------------ */
/* App navigation                                                      */
/* ------------------------------------------------------------------ */

describe('App navigation', () => {
  it('renders brand, all six primary nav links with correct hrefs, and local-only copy', async () => {
    renderAt('/', <App />);

    expect(screen.getByRole('link', { name: 'WHEREABOUTS overview' })).toHaveAttribute('href', '/');
    const nav = screen.getByRole('navigation', { name: 'Primary' });
    const expected: Array<[string, string]> = [
      ['Overview', '/'],
      ['Capture', '/capture'],
      ['Memories', '/memories'],
      ['Places', '/places'],
      ['Compare', '/compare'],
      ['Insights', '/insights'],
      ['Settings', '/settings'],
    ];
    for (const [label, href] of expected) {
      expect(within(nav).getByRole('link', { name: label })).toHaveAttribute('href', href);
    }
    expect(within(nav).getByRole('link', { name: 'Overview' })).toHaveClass('active');
    expect(screen.getByText(/Local only\. Your scenes never leave this computer/)).toBeInTheDocument();
  });

  it('marks the current section active and still renders nav on an unknown route', async () => {
    renderAt('/definitely-not-a-page', <App />);

    expect(await screen.findByRole('heading', { name: 'Nothing remembered here' })).toBeInTheDocument();
    const nav = screen.getByRole('navigation', { name: 'Primary' });
    expect(within(nav).getAllByRole('link')).toHaveLength(7);
    expect(screen.getByRole('link', { name: 'Back to overview' })).toHaveAttribute('href', '/');
  });

  it('applies the reduced-motion attribute from settings at app level', async () => {
    mocked.getSettings.mockResolvedValue(makeSettings({ reduced_motion: true }));
    renderAt('/', <App />);
    await waitFor(() =>
      expect(document.documentElement).toHaveAttribute('data-reduced-motion', 'true'),
    );
  });
});
