/**
 * API client tests (PRD §37): error-envelope parsing is the contract-critical
 * part — {"error":{"code","message"}} must surface as ApiError(status, code,
 * message), with safe fallbacks for non-JSON / malformed bodies and network
 * failure. fetch is mocked; no backend involved.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  ApiError,
  backupDownloadUrl,
  compareScenes,
  createScene,
  deleteScene,
  getHealth,
  getScene,
  listScenes,
  sceneImageUrl,
  sceneThumbnailUrl,
  searchScenes,
  updateSettings,
} from '../lib/api';

const fetchMock = vi.fn();

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: () => Promise.resolve(body),
  } as Response;
}

function nonJsonResponse(status: number): Response {
  return {
    ok: false,
    status,
    json: () => Promise.reject(new SyntaxError('Unexpected token < in JSON')),
  } as Response;
}

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('api success path', () => {
  it('GETs /api/v1/health and returns parsed JSON', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ status: 'ok', version: '0.1.0' }));
    await expect(getHealth()).resolves.toEqual({ status: 'ok', version: '0.1.0' });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/health');
  });

  it('returns undefined for 204 No Content without parsing a body', async () => {
    const res = { ok: true, status: 204, json: vi.fn(() => Promise.reject(new Error('no body'))) };
    fetchMock.mockResolvedValue(res);
    await expect(deleteScene('scene-1')).resolves.toBeUndefined();
    expect(res.json).not.toHaveBeenCalled();
  });

  it('URL-encodes scene ids in paths', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ id: 'a/b c' }));
    await getScene('a/b c');
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/scenes/a%2Fb%20c');
  });
});

describe('api error parsing', () => {
  it('parses the frozen {error:{code,message}} envelope', async () => {
    fetchMock.mockResolvedValue(
      jsonResponse({ error: { code: 'model_download_failed', message: 'Checksum mismatch.' } }, 503),
    );
    const err = await getHealth().catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    const apiErr = err as ApiError;
    expect(apiErr.name).toBe('ApiError');
    expect(apiErr.status).toBe(503);
    expect(apiErr.code).toBe('model_download_failed');
    expect(apiErr.message).toBe('Checksum mismatch.');
  });

  it('falls back to request_failed + generic message for a non-JSON error body', async () => {
    fetchMock.mockResolvedValue(nonJsonResponse(500));
    const err = (await getHealth().catch((e: unknown) => e)) as ApiError;
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(500);
    expect(err.code).toBe('request_failed');
    expect(err.message).toBe('Request failed (500).');
  });

  it('falls back when the envelope is malformed (missing/wrong-typed fields)', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ error: { code: 42, message: '' } }, 422));
    const err = (await getHealth().catch((e: unknown) => e)) as ApiError;
    expect(err.status).toBe(422);
    expect(err.code).toBe('request_failed');
    expect(err.message).toBe('Request failed (422).');
  });

  it('keeps a valid code even if the message is missing', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ error: { code: 'file_too_large' } }, 413));
    const err = (await getHealth().catch((e: unknown) => e)) as ApiError;
    expect(err.code).toBe('file_too_large');
    expect(err.message).toBe('Request failed (413).');
  });

  it('maps a network failure to status 0 / network_unreachable', async () => {
    fetchMock.mockRejectedValue(new TypeError('Failed to fetch'));
    const err = (await getHealth().catch((e: unknown) => e)) as ApiError;
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(0);
    expect(err.code).toBe('network_unreachable');
    expect(err.message).toMatch(/Could not reach the local WHEREABOUTS service/);
  });
});

describe('api request shaping', () => {
  it('listScenes omits undefined/empty params and encodes the rest', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ items: [], total: 0 }));
    await listScenes({ limit: 24, offset: 0, q: 'cell phone', tag: '', sort: 'recent' });
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/scenes?limit=24&offset=0&q=cell+phone&sort=recent');
  });

  it('searchScenes maps params to snake_case query keys', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ query: 'cup', items: [], total: 0 }));
    await searchScenes({ q: 'cup', min_confidence: 0.5, limit: 10 });
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/search?q=cup&limit=10&min_confidence=0.5');
  });

  it('compareScenes POSTs JSON with a JSON content type', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ rows: [] }));
    await compareScenes('scene-a', 'scene-b');
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe('/api/v1/compare');
    expect(init.method).toBe('POST');
    expect(init.headers).toMatchObject({ 'Content-Type': 'application/json' });
    expect(JSON.parse(init.body as string)).toEqual({ scene_a_id: 'scene-a', scene_b_id: 'scene-b' });
  });

  it('updateSettings PATCHes only the given partial', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ reduced_motion: true }));
    await updateSettings({ reduced_motion: true });
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe('/api/v1/settings');
    expect(init.method).toBe('PATCH');
    expect(JSON.parse(init.body as string)).toEqual({ reduced_motion: true });
  });

  it('createScene sends multipart FormData (no JSON content type), trims and joins tags', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ id: 'scene-9' }, 202));
    const file = new File(['fake-jpeg'], 'desk.jpg', { type: 'image/jpeg' });
    await createScene({ file, title: '  Desk  ', note: '  ', tags: [' office ', '', 'home'] });
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe('/api/v1/scenes');
    expect(init.method).toBe('POST');
    expect(init.headers).not.toHaveProperty('Content-Type');
    const form = init.body as FormData;
    expect(form).toBeInstanceOf(FormData);
    expect((form.get('file') as File).name).toBe('desk.jpg');
    expect(form.get('title')).toBe('Desk');
    expect(form.get('note')).toBeNull(); // whitespace-only note omitted
    expect(form.get('tags')).toBe('office,home');
  });
});

describe('api URL helpers', () => {
  it('builds image/thumbnail/backup URLs with encoding', () => {
    expect(sceneImageUrl('scene-1')).toBe('/api/v1/scenes/scene-1/image?variant=normalized');
    expect(sceneImageUrl('scene-1', 'annotated')).toBe('/api/v1/scenes/scene-1/image?variant=annotated');
    expect(sceneThumbnailUrl('a b')).toBe('/api/v1/scenes/a%20b/thumbnail');
    expect(backupDownloadUrl('backup 2026.zip')).toBe('/api/v1/backup/download/backup%202026.zip');
  });
});
