"""Pydantic request/response schemas for the frozen /api/v1 contract.

Response models mirror docs/CONTRACTS.md exactly; no absolute paths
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


class SceneDetail(SceneSummary):
    detections: list[DetectionOut] = Field(default_factory=list)
    processing_error_code: str | None = None
    inference_ms: float | None = None


class SceneListResponse(BaseModel):
    items: list[SceneSummary]
    total: int


class PatchSceneRequest(BaseModel):
    title: str | None = None
    note: str | None = None
    tags: list[str] | str | None = None


class PatchDetectionRequest(BaseModel):
    display_label: str | None = None
    is_hidden: bool | None = None


class DeletedResponse(BaseModel):
    deleted: bool = True


class SearchItem(BaseModel):
    scene: SceneSummary
    detection: DetectionOut | None = None
    match_reason: str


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


class ModelStatusResponse(BaseModel):
    provider_id: str
    name: str
    state: Literal["ready", "not_installed", "loading", "error"]
    detail: str = ""
    download_size_mb: float | None = None
    license: str | None = None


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
    model_variant: Literal["nano", "tiny"]
    theme: str = "light"
    reduced_motion: bool = False
    max_upload_mb: int


class SettingsPatchRequest(BaseModel):
    confidence_threshold: float | None = None
    inference_size: int | None = None
    model_variant: str | None = None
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
