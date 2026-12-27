"""Pydantic request/response schemas for the frozen /api/v1 contract.

Response models mirror docs/API.md exactly; no absolute paths
ever appear in a response.  Request models are permissive about
unknown fields at the schema layer — services validate field sets so
error codes stay structured (``validation_error``).
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

SceneStatus = Literal["pending", "processing", "completed", "failed", "skipped"]


class DetectionOut(BaseModel):
    id: str
    scene_id: str
    class_label: str
    display_label: str
    confidence: float
    x1: float
    y1: float
    x2: float
    y2: float
    is_hidden: bool
    is_user_edited: bool
    # V2: video keyframe time (null for still photos) + provenance.
    frame_timestamp_ms: int | None = None
    source: Literal["detector", "open_vocab"] = "detector"


class SceneSummary(BaseModel):
    id: str
    title: str = ""
    note: str = ""
    tags: list[str] = Field(default_factory=list)
    captured_at: str | None = None
    created_at: str | None = None
    status: SceneStatus
    detection_count: int = 0
    top_labels: list[str] = Field(default_factory=list)
    width: int | None = None
    height: int | None = None
    provider_id: str | None = None
    model_name: str | None = None
    is_demo: bool = False
    # V2 fields (always sent by the v2 backend).
    media_type: Literal["image", "video"] = "image"
    place_id: str | None = None
    place_name: str | None = None
    duration_ms: int | None = None
    frame_count: int = 0


class SceneFrame(BaseModel):
    timestamp_ms: int
    detection_count: int = 0


class SceneDetail(SceneSummary):
    detections: list[DetectionOut] = Field(default_factory=list)
    processing_error_code: str | None = None
    inference_ms: float | None = None
    # V2: sampled keyframes for video scenes ([] for photos).
    frames: list[SceneFrame] = Field(default_factory=list)


class SceneListResponse(BaseModel):
    items: list[SceneSummary]
    total: int


class PatchSceneRequest(BaseModel):
    title: str | None = None
    note: str | None = None
    tags: list[str] | str | None = None
    # V2: place assignment; explicit null unassigns.
    place_id: str | None = None


class PatchDetectionRequest(BaseModel):
    display_label: str | None = None
    is_hidden: bool | None = None


class DeletedResponse(BaseModel):
    deleted: bool = True


class SearchItem(BaseModel):
    scene: SceneSummary
    detection: DetectionOut | None = None
    match_reason: str
    # V2 free-text search. ``score`` is the raw cosine similarity for
    # semantic hits (not a probability / confidence percentage).
    match_kind: Literal["category", "semantic", "open_vocab"] = "category"
    score: float | None = None
    timestamp_ms: int | None = None


class SearchResponse(BaseModel):
    query: str
    resolved_category: str | None = None
    supported: bool
    items: list[SearchItem]
    total: int


class CompareRequest(BaseModel):
    scene_a_id: str
    scene_b_id: str


class CompareRow(BaseModel):
    label: str
    count_a: int
    count_b: int
    delta: int
    state: Literal[
        "appeared", "not_detected_in_b", "increased", "decreased", "unchanged"
    ]
    avg_confidence_a: float | None = None
    avg_confidence_b: float | None = None


class CompareResponse(BaseModel):
    a: SceneSummary
    b: SceneSummary
    rows: list[CompareRow]
    summary: str
    caveat: str


class ModelHealth(BaseModel):
    provider: str
    state: Literal["ready", "not_installed", "loading", "error"]
    name: str


class HealthResponse(BaseModel):
    status: str = "ok"
    version: str
    database: Literal["ok", "error"]
    storage: Literal["ok", "error"]
    model: ModelHealth


class SystemInfoResponse(BaseModel):
    version: str
    supported_formats: list[str] = Field(
        default_factory=lambda: ["jpeg", "png", "webp"]
    )
    local_only: bool = True
    data_dir_name: str = "data"
    categories: list[str]


class ModelVariantOption(BaseModel):
    variant: Literal["nano", "tiny", "small"]
    name: str | None = None
    download_size_mb: float | None = None
    note: str | None = None
    installed: bool = False


class ModelStatusResponse(BaseModel):
    provider_id: str
    name: str
    state: Literal["ready", "not_installed", "loading", "error"]
    detail: str = ""
    download_size_mb: float | None = None
    license: str | None = None
    # V2: selected variant + options with speed/accuracy notes.
    variant: Literal["nano", "tiny", "small"] | None = None
    variants: list[ModelVariantOption] = Field(default_factory=list)


class SemanticStatusResponse(BaseModel):
    state: Literal["ready", "not_installed", "error"]
    model_id: str
    name: str
    license: str
    download_size_mb: float
    detail: str = ""


class SemanticBackfillResponse(BaseModel):
    scenes_considered: int = 0
    scenes_embedded: int = 0
    detections_embedded: int = 0
    skipped: int = 0


class PlaceOut(BaseModel):
    id: str
    name: str
    icon: str | None = None
    color: str | None = None
    scene_count: int = 0
    last_scene_at: str | None = None
    created_at: str | None = None


class PlaceListResponse(BaseModel):
    items: list[PlaceOut]


class PlacePresence(BaseModel):
    label: str
    last_seen_at: str | None = None
    scene_count: int = 0
    total_detections: int = 0


class PlaceChangeEvent(BaseModel):
    label: str
    kind: Literal["appeared", "not_detected_since", "returned"]
    at: str | None = None
    scene_id: str
    caveat: str


class PlaceSuggestion(BaseModel):
    kind: str
    label: str | None = None
    message: str
    last_seen_at: str | None = None


class PlaceDetailResponse(PlaceOut):
    latest_scene: SceneSummary | None = None
    presence: list[PlacePresence] = Field(default_factory=list)
    changes: list[PlaceChangeEvent] = Field(default_factory=list)
    suggestions: list[PlaceSuggestion] = Field(default_factory=list)


class TopCategory(BaseModel):
    label: str
    count: int


class RecentCategory(BaseModel):
    label: str
    last_seen_at: str | None = None


class StorageUsage(BaseModel):
    total_bytes: int = 0
    library_bytes: int = 0
    thumbnails_bytes: int = 0
    annotated_bytes: int = 0
    models_bytes: int = 0
    backups_bytes: int = 0


class InsightsResponse(BaseModel):
    total_scenes: int
    total_detections: int
    scenes_this_week: int
    top_categories: list[TopCategory]
    recent_categories: list[RecentCategory]
    storage: StorageUsage
    pending_jobs: int


class SettingsOut(BaseModel):
    confidence_threshold: float
    inference_size: int
    model_variant: Literal["nano", "tiny", "small"]
    semantic_enabled: bool = True
    theme: str = "light"
    reduced_motion: bool = False
    max_upload_mb: int


class SettingsPatchRequest(BaseModel):
    confidence_threshold: float | None = None
    inference_size: int | None = None
    model_variant: str | None = None
    semantic_enabled: bool | None = None
    theme: str | None = None
    reduced_motion: bool | None = None
    max_upload_mb: int | None = None

    model_config = {"extra": "allow"}


class BackupExportResponse(BaseModel):
    filename: str
    size_bytes: int
    created_at: str


class BackupRestoreResponse(BaseModel):
    restored_scenes: int


class CleanupResponse(BaseModel):
    removed_bytes: int


class DeleteAllRequest(BaseModel):
    confirm: str | None = None


# Re-exported for callers that prefer a single schemas module.
__all__ = [name for name in dir() if not name.startswith("_")]  # noqa: F822
AnyDict = dict[str, Any]
