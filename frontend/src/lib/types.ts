/** Types mirroring docs/CONTRACTS.md (frozen API, /api/v1). */

export type ModelState = 'ready' | 'not_installed' | 'loading' | 'error';
export type SceneStatus = 'pending' | 'processing' | 'completed' | 'failed' | 'skipped';

export interface Health {
  status: string;
  version: string;
  database: 'ok' | 'error';
  storage: 'ok' | 'error';
  model: { provider: string; state: ModelState; name: string };
}

export interface SystemInfo {
  version: string;
  supported_formats: string[];
  local_only: boolean;
  data_dir_name: string;
  categories: string[];
}

export interface ModelStatus {
  provider_id: string;
  name: string;
  state: ModelState;
  detail: string;
  download_size_mb: number;
  license: string;
}

export interface SceneSummary {
  id: string;
  title: string;
  note: string;
  tags: string[];
  captured_at: string;
  created_at: string;
  status: SceneStatus;
  detection_count: number;
  top_labels: string[];
  width: number;
  height: number;
  provider_id: string;
  model_name: string;
  is_demo: boolean;
}

export interface Detection {
  id: string;
  scene_id: string;
  class_label: string;
  display_label: string;
  confidence: number;
  /** Normalized 0..1 box coordinates. */
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  is_hidden: boolean;
  is_user_edited: boolean;
}

export interface SceneDetail extends SceneSummary {
  detections: Detection[];
  processing_error_code: string | null;
  inference_ms: number | null;
}

export interface SceneList {
  items: SceneSummary[];
  total: number;
}

export interface ListScenesParams {
  limit?: number;
  offset?: number;
  q?: string;
  tag?: string;
  status?: SceneStatus;
  sort?: 'recent' | 'oldest';
}

export interface CreateSceneInput {
  file: File | Blob;
  filename?: string;
  title?: string;
  note?: string;
  tags?: string[];
  capturedAt?: string;
}

export interface UpdateSceneInput {
  title?: string;
  note?: string;
  tags?: string[];
}

export interface SearchItem {
  scene: SceneSummary;
  detection: Detection | null;
  match_reason: string;
}

export interface SearchResult {
  query: string;
  resolved_category: string | null;
  supported: boolean;
  items: SearchItem[];
  total: number;
}

export interface SearchParams {
  q: string;
  limit?: number;
  offset?: number;
  min_confidence?: number;
  tag?: string;
  from?: string;
  to?: string;
}

export type CompareState =
  | 'appeared'
  | 'not_detected_in_b'
  | 'increased'
  | 'decreased'
  | 'unchanged';

export interface CompareRow {
  label: string;
  count_a: number;
  count_b: number;
  delta: number;
  state: CompareState;
  avg_confidence_a: number | null;
  avg_confidence_b: number | null;
}

export interface CompareResult {
  a: SceneSummary;
  b: SceneSummary;
  rows: CompareRow[];
  summary: string;
  caveat: string;
}

export interface UpdateDetectionInput {
  display_label?: string;
  is_hidden?: boolean;
}

export interface InsightsSummary {
  total_scenes: number;
  total_detections: number;
  scenes_this_week: number;
  top_categories: { label: string; count: number }[];
  recent_categories: { label: string; last_seen_at: string }[];
  storage: {
    total_bytes: number;
    library_bytes: number;
    thumbnails_bytes: number;
    annotated_bytes: number;
    models_bytes: number;
    backups_bytes: number;
  };
  pending_jobs: number;
}

export interface Settings {
  confidence_threshold: number;
  inference_size: number;
  model_variant: 'nano' | 'tiny';
  theme: 'light';
  reduced_motion: boolean;
  max_upload_mb: number;
}

export type SettingsPatch = Partial<Settings>;

export interface BackupExport {
  filename: string;
  size_bytes: number;
  created_at: string;
}

export interface BackupRestore {
  restored_scenes: number;
}

export interface ApiErrorBody {
  error: { code: string; message: string };
}
