/** Types mirroring the API in docs/API.md (/api/v1). */

export type ModelState = 'ready' | 'not_installed' | 'loading' | 'error';
export type SceneStatus = 'pending' | 'processing' | 'completed' | 'failed' | 'skipped';
/** V2 additions. */
export type ModelVariant = 'nano' | 'tiny' | 'small';
export type MediaType = 'image' | 'video';
export type MatchKind = 'category' | 'semantic' | 'open_vocab';
export type SemanticState = 'ready' | 'not_installed' | 'error';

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

export interface ModelVariantOption {
  variant: ModelVariant;
  name?: string;
  download_size_mb?: number | null;
  /** Honest speed/accuracy note from the backend, when provided. */
  note?: string;
  installed?: boolean;
}

export interface ModelStatus {
  provider_id: string;
  name: string;
  state: ModelState;
  detail: string;
  download_size_mb: number;
  license: string;
  /** V2: currently selected variant and the options on offer. */
  variant?: ModelVariant;
  variants?: ModelVariantOption[];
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
  /** V2 fields. Optional so v1 payloads/fixtures stay valid; v2 backend always sends them. */
  media_type?: MediaType;
  place_id?: string | null;
  place_name?: string | null;
  duration_ms?: number | null;
  frame_count?: number;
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
  /** V2: keyframe time for video detections; null/absent for still photos. */
  frame_timestamp_ms?: number | null;
  source?: 'detector' | 'open_vocab';
}

export interface SceneFrame {
  timestamp_ms: number;
  detection_count: number;
}

export interface SceneDetail extends SceneSummary {
  detections: Detection[];
  processing_error_code: string | null;
  inference_ms: number | null;
  /** V2: sampled keyframes for video scenes (empty/absent for photos). */
  frames?: SceneFrame[];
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
  /** V2: assign the new scene (photo or video) to a place. */
  placeId?: string | null;
}

export interface UpdateSceneInput {
  title?: string;
  note?: string;
  tags?: string[];
  /** V2: place assignment; null unassigns. */
  place_id?: string | null;
}

export interface SearchItem {
  scene: SceneSummary;
  detection: Detection | null;
  match_reason: string;
  /** V2 free-text search. Semantic hits say so in match_reason
      ("visually similar to ...") and never claim object identity. */
  match_kind?: MatchKind;
  score?: number | null;
  /** V2: for video hits, where in the clip the match was detected. */
  timestamp_ms?: number | null;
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
  model_variant: ModelVariant;
  /** V2: semantic (free-text similarity) search on/off. Optional for v1 payloads. */
  semantic_enabled?: boolean;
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

/* ---- V2: places -------------------------------------------------------- */

export interface Place {
  id: string;
  name: string;
  icon: string | null;
  color: string | null;
  scene_count: number;
  last_scene_at: string | null;
  created_at: string;
}

export interface PlaceList {
  items: Place[];
}

export interface CreatePlaceInput {
  name: string;
  icon?: string | null;
  color?: string | null;
}

export type UpdatePlaceInput = Partial<CreatePlaceInput>;

export interface PlacePresence {
  label: string;
  last_seen_at: string;
  scene_count: number;
  total_detections: number;
}

/** Category-level only: a category appearing/vanishing is not proof that a
    specific physical item moved. `caveat` carries that wording from the API. */
export interface ChangeEvent {
  label: string;
  kind: 'appeared' | 'not_detected_since' | 'returned';
  at: string;
  scene_id: string;
  caveat: string;
}

export interface PlaceSuggestion {
  kind: string;
  label: string;
  message: string;
  last_seen_at: string | null;
}

export interface PlaceDetail extends Place {
  latest_scene: SceneSummary | null;
  presence: PlacePresence[];
  changes: ChangeEvent[];
  suggestions: PlaceSuggestion[];
}

/* ---- V2: semantic (free-text similarity) model ------------------------- */

export interface SemanticStatus {
  state: SemanticState;
  model_id: string;
  name: string;
  license: string;
  download_size_mb: number;
  detail: string;
}
