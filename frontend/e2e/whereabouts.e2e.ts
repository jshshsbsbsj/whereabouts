/**
 * WHEREABOUTS E2E smoke specs (PRD §38).
 *
 * NOT executed in Batch B-2: @playwright/test is not installed and no
 * browsers were downloaded (see playwright.config.ts header for run steps).
 *
 * Every /api/v1 call is mocked with page.route using contract-shaped
 * fixtures (docs/CONTRACTS.md), so the suite needs only the Vite dev
 * server — no backend and no model weights. Selectors are role/label
 * based, matching the accessibility contract the unit tests assert.
 */
import { expect, test, type Page, type Route } from '@playwright/test';

const sceneA = {
  id: 'scene-a',
  title: 'Desk before',
  note: '',
  tags: ['office'],
  captured_at: '2026-12-19T10:00:00Z',
  created_at: '2026-12-19T10:05:00Z',
  status: 'completed',
  detection_count: 2,
  top_labels: ['backpack', 'cup'],
  width: 1600,
  height: 1200,
  provider_id: 'yolox',
  model_name: 'yolox-nano',
  is_demo: false,
};
const sceneB = { ...sceneA, id: 'scene-b', title: 'Desk after', captured_at: '2026-12-20T10:00:00Z' };

const detection = {
  id: 'det-1',
  scene_id: 'scene-a',
  class_label: 'backpack',
  display_label: '',
  confidence: 0.87,
  x1: 0.25,
  y1: 0.125,
  x2: 0.75,
  y2: 0.625,
  is_hidden: false,
  is_user_edited: false,
};

const settings = {
  confidence_threshold: 0.35,
  inference_size: 416,
  model_variant: 'nano',
  theme: 'light',
  reduced_motion: false,
  max_upload_mb: 25,
};

// 1x1 transparent PNG for image/thumbnail endpoints.
const PNG_1PX = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8Xw8AAwMCAO+ip1sAAAAASUVORK5CYII=',
  'base64',
);

function json(route: Route, body: unknown, status = 200) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
}

/** Install contract-shaped mocks for the whole /api/v1 surface the UI uses. */
async function mockApi(page: Page) {
  const state = { settings: { ...settings } };

  await page.route('**/api/v1/**', async (route) => {
    const url = new URL(route.request().url());
    const path = url.pathname.replace('/api/v1', '');
    const method = route.request().method();

    if (path === '/health') {
      return json(route, {
        status: 'ok',
        version: '0.1.0',
        database: 'ok',
        storage: 'ok',
        model: { provider: 'yolox', state: 'ready', name: 'yolox-nano' },
      });
    }
    if (path === '/system/info') {
      return json(route, {
        version: '0.1.0',
        supported_formats: ['jpeg', 'png', 'webp'],
        local_only: true,
        data_dir_name: 'data',
        categories: ['backpack', 'cup', 'chair', 'laptop'],
      });
    }
    if (path === '/model/status') {
      return json(route, {
        provider_id: 'yolox',
        name: 'YOLOX-Nano',
        state: 'ready',
        detail: 'Weights verified.',
        download_size_mb: 3.7,
        license: 'Apache-2.0',
      });
    }
    if (path === '/settings' && method === 'GET') return json(route, state.settings);
    if (path === '/settings' && method === 'PATCH') {
      const patch = route.request().postDataJSON() as Partial<typeof settings>;
      state.settings = { ...state.settings, ...patch };
      return json(route, state.settings);
    }
    if (path === '/insights/summary') {
      return json(route, {
        total_scenes: 2,
        total_detections: 4,
        scenes_this_week: 2,
        top_categories: [{ label: 'backpack', count: 2 }],
        recent_categories: [{ label: 'backpack', last_seen_at: sceneB.captured_at }],
        storage: {
          total_bytes: 4096,
          library_bytes: 2048,
          thumbnails_bytes: 1024,
          annotated_bytes: 512,
          models_bytes: 256,
          backups_bytes: 256,
        },
        pending_jobs: 0,
      });
    }
    if (path === '/scenes' && method === 'GET') {
      return json(route, { items: [sceneB, sceneA], total: 2 });
    }
    if (path === '/search') {
      const q = url.searchParams.get('q') ?? '';
      if (q.toLowerCase().includes('backpack')) {
        return json(route, {
          query: q,
          resolved_category: 'backpack',
          supported: true,
          total: 1,
          items: [{ scene: sceneA, detection, match_reason: 'Detected backpack in this scene' }],
        });
      }
      return json(route, { query: q, resolved_category: null, supported: false, items: [], total: 0 });
    }
    if (path === '/compare' && method === 'POST') {
      return json(route, {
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
        ],
      });
    }
    if (/^\/scenes\/[^/]+\/(image|thumbnail)$/.test(path)) {
      return route.fulfill({ status: 200, contentType: 'image/png', body: PNG_1PX });
    }
    if (/^\/scenes\/[^/]+$/.test(path) && method === 'GET') {
      return json(route, { ...sceneA, detections: [detection], processing_error_code: null, inference_ms: 142 });
    }
    return json(route, { error: { code: 'not_found', message: `No mock for ${method} ${path}` } }, 404);
  });
}

test.beforeEach(async ({ page }) => {
  await mockApi(page);
});

test('overview loads with primary navigation and local-only copy', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: /Your visual memory/ })).toBeVisible();
  const nav = page.getByRole('navigation', { name: 'Primary' });
  for (const label of ['Overview', 'Capture', 'Memories', 'Compare', 'Insights', 'Settings']) {
    await expect(nav.getByRole('link', { name: label })).toBeVisible();
  }
  await expect(page.getByText(/Local only\. Your scenes never leave this computer/)).toBeVisible();
});

test('memories search finds a scene; unsupported query shows the no-results state', async ({ page }) => {
  await page.goto('/memories');
  const search = page.getByLabel(/Search detected categories/);
  await search.fill('backpack');
  await expect(page.getByText('Desk before')).toBeVisible();
  await expect(page.getByText(/backpack last detected in a saved scene/)).toBeVisible();

  await search.fill('wallet');
  await expect(page.getByRole('heading', { name: 'No matching scenes' })).toBeVisible();
  await expect(page.getByText(/not one of the supported detection categories/)).toBeVisible();
});

test('scene detail evidence box selects by click and by keyboard', async ({ page }) => {
  await page.goto('/memories/scene-a');
  await expect(page.getByRole('heading', { name: 'Desk before' })).toBeVisible();
  // Overlay boxes render on the clean photo, not the annotated variant.
  await page.getByRole('button', { name: 'Clean photo' }).click();

  const box = page.getByRole('button', { name: 'Backpack, 87% confidence' });
  await expect(box).toBeVisible();
  await box.click();
  await expect(box).toHaveAttribute('aria-pressed', 'true');

  await box.focus();
  await page.keyboard.press('Enter');
  await expect(box).toHaveAttribute('aria-pressed', 'false');
});

test('compare shows the caveat up front and in results', async ({ page }) => {
  await page.goto('/compare');
  await expect(page.getByRole('note').first()).toContainText(/does not mean an item is gone/);

  await page.getByRole('button', { name: 'Compare detections' }).click();
  const results = page.getByRole('region', { name: 'Comparison results' });
  await expect(results.getByRole('note')).toContainText(/Category-level comparison only/);
  await expect(results.getByText('Not detected in B')).toBeVisible();
});

test('settings reduced-motion toggle saves and applies to the document', async ({ page }) => {
  await page.goto('/settings');
  const toggle = page.getByRole('checkbox', { name: /Reduce motion/ });
  await expect(toggle).not.toBeChecked();
  await toggle.check();
  await expect(page.getByText('Settings saved on this device.')).toBeVisible();
  await expect(page.locator('html')).toHaveAttribute('data-reduced-motion', 'true');

  await page.reload();
  await expect(page.getByRole('checkbox', { name: /Reduce motion/ })).toBeChecked();
});
