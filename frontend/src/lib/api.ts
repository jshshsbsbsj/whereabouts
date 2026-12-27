import type {
  BackupExport,
  BackupRestore,
  CompareResult,
  CreateSceneInput,
  Detection,
  Health,
  InsightsSummary,
  ListScenesParams,
  CreatePlaceInput,
  ModelStatus,
  Place,
  PlaceDetail,
  PlaceList,
  SceneDetail,
  SceneList,
  SceneSummary,
  SearchParams,
  SearchResult,
  SemanticStatus,
  Settings,
  SettingsPatch,
  SystemInfo,
  UpdateDetectionInput,
  UpdatePlaceInput,
  UpdateSceneInput,
} from './types';

export const API_BASE = '/api/v1';

/** Error parsed from the frozen {error:{code,message}} envelope. */
export class ApiError extends Error {
  readonly code: string;
  readonly status: number;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
  }
}

async function parseError(res: Response): Promise<ApiError> {
  let code = 'request_failed';
  let message = `Request failed (${res.status}).`;
  try {
    const body: unknown = await res.json();
    if (
      body !== null &&
      typeof body === 'object' &&
      'error' in body &&
      body.error !== null &&
      typeof body.error === 'object'
    ) {
      const err = body.error as { code?: unknown; message?: unknown };
      if (typeof err.code === 'string' && err.code) code = err.code;
      if (typeof err.message === 'string' && err.message) message = err.message;
    }
  } catch {
    // Non-JSON error body: keep the generic message above.
  }
  return new ApiError(res.status, code, message);
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: {
        ...(init?.body && !(init.body instanceof FormData)
          ? { 'Content-Type': 'application/json' }
          : {}),
        ...init?.headers,
      },
    });
  } catch {
    throw new ApiError(
      0,
      'network_unreachable',
      'Could not reach the local WHEREABOUTS service. Is the backend running?',
    );
  }
  if (!res.ok) throw await parseError(res);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

function queryString(params: Record<string, string | number | undefined>): string {
  const qs = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') qs.set(key, String(value));
  }
  const s = qs.toString();
  return s ? `?${s}` : '';
}

/* ---- System & model ---------------------------------------------------- */

export function getHealth(): Promise<Health> {
  return request('/health');
}

export function getSystemInfo(): Promise<SystemInfo> {
  return request('/system/info');
}

export function getModelStatus(): Promise<ModelStatus> {
  return request('/model/status');
}

export function installModel(): Promise<ModelStatus> {
  return request('/model/install', { method: 'POST' });
}

/* ---- Semantic model (V2 free-text similarity search) -------------------- */

export function getSemanticStatus(): Promise<SemanticStatus> {
  return request('/semantic/status');
}

/** Explicit user action only: downloads + checksum-verifies the model. */
export function installSemanticModel(): Promise<SemanticStatus> {
  return request('/semantic/install', { method: 'POST' });
}

/* ---- Places (V2) -------------------------------------------------------- */

export function listPlaces(): Promise<PlaceList> {
  return request('/places');
}

export function createPlace(input: CreatePlaceInput): Promise<Place> {
  return request('/places', { method: 'POST', body: JSON.stringify(input) });
}

export function getPlace(id: string): Promise<PlaceDetail> {
  return request(`/places/${encodeURIComponent(id)}`);
}

export function updatePlace(id: string, patch: UpdatePlaceInput): Promise<Place> {
  return request(`/places/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: JSON.stringify(patch),
  });
}

/** Scenes are kept; their place_id becomes null. */
export function deletePlace(id: string): Promise<{ deleted: boolean }> {
  return request(`/places/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

/* ---- Scenes ------------------------------------------------------------ */

export function createScene(input: CreateSceneInput): Promise<SceneSummary> {
  const form = new FormData();
  form.append('file', input.file, input.filename ?? (input.file instanceof File ? input.file.name : 'capture.jpg'));
  if (input.title?.trim()) form.append('title', input.title.trim());
  if (input.note?.trim()) form.append('note', input.note.trim());
  const tags = (input.tags ?? []).map((t) => t.trim()).filter(Boolean);
  if (tags.length) form.append('tags', tags.join(','));
  if (input.capturedAt) form.append('captured_at', input.capturedAt);
  if (input.placeId) form.append('place_id', input.placeId);
  return request('/scenes', { method: 'POST', body: form });
}

export function listScenes(params: ListScenesParams = {}): Promise<SceneList> {
  return request(
    `/scenes${queryString({
      limit: params.limit,
      offset: params.offset,
      q: params.q,
      tag: params.tag,
      status: params.status,
      sort: params.sort,
    })}`,
  );
}

export function getScene(id: string): Promise<SceneDetail> {
  return request(`/scenes/${encodeURIComponent(id)}`);
}

export function updateScene(id: string, patch: UpdateSceneInput): Promise<SceneDetail> {
  return request(`/scenes/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: JSON.stringify(patch),
  });
}

export function deleteScene(id: string): Promise<{ deleted: boolean }> {
  return request(`/scenes/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

export function retryScene(id: string): Promise<SceneDetail> {
  return request(`/scenes/${encodeURIComponent(id)}/retry`, { method: 'POST' });
}

export function sceneImageUrl(id: string, variant: 'normalized' | 'annotated' = 'normalized'): string {
  return `${API_BASE}/scenes/${encodeURIComponent(id)}/image?variant=${variant}`;
}

export function sceneThumbnailUrl(id: string): string {
  return `${API_BASE}/scenes/${encodeURIComponent(id)}/thumbnail`;
}

/** V2: playable video file for a video scene (range requests if supported). */
export function sceneVideoUrl(id: string): string {
  return `${API_BASE}/scenes/${encodeURIComponent(id)}/video`;
}

/** V2: sampled keyframe image at (or nearest to) a video timestamp. */
export function sceneFrameUrl(id: string, timestampMs: number): string {
  return `${API_BASE}/scenes/${encodeURIComponent(id)}/frame?timestamp_ms=${Math.max(0, Math.round(timestampMs))}`;
}

/* ---- Search & compare --------------------------------------------------- */

export function searchScenes(params: SearchParams): Promise<SearchResult> {
  return request(
    `/search${queryString({
      q: params.q,
      limit: params.limit,
      offset: params.offset,
      min_confidence: params.min_confidence,
      tag: params.tag,
      from: params.from,
      to: params.to,
    })}`,
  );
}

export function compareScenes(sceneAId: string, sceneBId: string): Promise<CompareResult> {
  return request('/compare', {
    method: 'POST',
    body: JSON.stringify({ scene_a_id: sceneAId, scene_b_id: sceneBId }),
  });
}

export function updateDetection(id: string, patch: UpdateDetectionInput): Promise<Detection> {
  return request(`/detections/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: JSON.stringify(patch),
  });
}

/* ---- Insights, settings, backup, storage -------------------------------- */

export function getInsightsSummary(): Promise<InsightsSummary> {
  return request('/insights/summary');
}

export function getSettings(): Promise<Settings> {
  return request('/settings');
}

export function updateSettings(patch: SettingsPatch): Promise<Settings> {
  return request('/settings', { method: 'PATCH', body: JSON.stringify(patch) });
}

export function exportBackup(): Promise<BackupExport> {
  return request('/backup/export', { method: 'POST' });
}

export function backupDownloadUrl(filename: string): string {
  return `${API_BASE}/backup/download/${encodeURIComponent(filename)}`;
}

export function restoreBackup(file: File): Promise<BackupRestore> {
  const form = new FormData();
  form.append('file', file, file.name);
  return request('/backup/restore', { method: 'POST', body: form });
}

export function cleanupCache(): Promise<{ removed_bytes: number }> {
  return request('/storage/cleanup-cache', { method: 'POST' });
}

export function deleteAllData(): Promise<{ deleted: boolean }> {
  return request('/data/all', {
    method: 'DELETE',
    body: JSON.stringify({ confirm: 'DELETE' }),
  });
}
