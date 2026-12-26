/** Shared contract-shaped fixtures (docs/CONTRACTS.md). Test-only data. */
import type {
  Detection,
  Health,
  InsightsSummary,
  ModelStatus,
  SceneDetail,
  SceneSummary,
  Settings,
  SystemInfo,
} from '../lib/types';

export function makeScene(overrides: Partial<SceneSummary> = {}): SceneSummary {
  return {
    id: 'scene-1',
    title: 'Desk by the window',
    note: '',
    tags: ['office'],
    captured_at: '2026-12-20T10:00:00Z',
    created_at: '2026-12-20T10:05:00Z',
    status: 'completed',
    detection_count: 2,
    top_labels: ['backpack', 'cup'],
    width: 1600,
    height: 1200,
    provider_id: 'yolox',
    model_name: 'yolox-nano',
    is_demo: false,
    ...overrides,
  };
}

export function makeDetection(overrides: Partial<Detection> = {}): Detection {
  return {
    id: 'det-1',
    scene_id: 'scene-1',
    class_label: 'backpack',
    display_label: '',
    confidence: 0.87,
    x1: 0.25,
    y1: 0.125,
    x2: 0.75,
    y2: 0.625,
    is_hidden: false,
    is_user_edited: false,
    ...overrides,
  };
}

export function makeSceneDetail(overrides: Partial<SceneDetail> = {}): SceneDetail {
  return {
    ...makeScene(),
    detections: [makeDetection()],
    processing_error_code: null,
    inference_ms: 142,
    ...overrides,
  };
}

export function makeSettings(overrides: Partial<Settings> = {}): Settings {
  return {
    confidence_threshold: 0.35,
    inference_size: 416,
    model_variant: 'nano',
    theme: 'light',
    reduced_motion: false,
    max_upload_mb: 25,
    ...overrides,
  };
}

export function makeHealth(overrides: Partial<Health> = {}): Health {
  return {
    status: 'ok',
    version: '0.1.0',
    database: 'ok',
    storage: 'ok',
    model: { provider: 'yolox', state: 'ready', name: 'yolox-nano' },
    ...overrides,
  };
}

export function makeModelStatus(overrides: Partial<ModelStatus> = {}): ModelStatus {
  return {
    provider_id: 'yolox',
    name: 'YOLOX-Nano',
    state: 'ready',
    detail: 'Weights verified.',
    download_size_mb: 3.7,
    license: 'Apache-2.0',
    ...overrides,
  };
}

export function makeSystemInfo(overrides: Partial<SystemInfo> = {}): SystemInfo {
  return {
    version: '0.1.0',
    supported_formats: ['jpeg', 'png', 'webp'],
    local_only: true,
    data_dir_name: 'data',
    categories: ['backpack', 'cup', 'chair', 'laptop'],
    ...overrides,
  };
}

export function makeInsights(overrides: Partial<InsightsSummary> = {}): InsightsSummary {
  return {
    total_scenes: 2,
    total_detections: 5,
    scenes_this_week: 1,
    top_categories: [{ label: 'backpack', count: 2 }],
    recent_categories: [{ label: 'backpack', last_seen_at: '2026-12-20T10:00:00Z' }],
    storage: {
      total_bytes: 4096,
      library_bytes: 2048,
      thumbnails_bytes: 1024,
      annotated_bytes: 512,
      models_bytes: 256,
      backups_bytes: 256,
    },
    pending_jobs: 0,
    ...overrides,
  };
}
