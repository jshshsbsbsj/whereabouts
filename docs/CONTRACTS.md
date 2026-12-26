# WHEREABOUTS — Frozen Contracts for Parallel Implementation (Batch A)
All agents: read PRD summary in docs/STAGE0_REPORT.md + this file. Work ONLY in owned files. No mock data in production paths. Normalized boxes 0..1. UTC ISO8601 timestamps. No absolute paths in API responses. Structured errors: {"error":{"code":"...","message":"..."}}.

## API (/api/v1)
- GET /health → {status:"ok", version, database:"ok"|"error", storage:"ok"|"error", model:{provider,state:"ready"|"not_installed"|"loading"|"error",name}}
- GET /system/info → {version, supported_formats:["jpeg","png","webp"], local_only:true, data_dir_name:"data", categories:[80 COCO labels]}
- GET /model/status → {provider_id,name,state,detail,download_size_mb,license}
- POST /model/install → downloads+verifies weights (explicit user action) → model status. 503 on failure w/ code model_download_failed.
- POST /scenes (multipart: file, title?, note?, tags? comma-sep, captured_at?) → 202 Scene. Validates decode/size(≤25MB)/pixels(≤40MP). Creates scene pending + job, enqueues.
- GET /scenes?limit&offset&q&tag&status&sort=recent|oldest → {items:[SceneSummary],total}
- GET /scenes/{id} → SceneDetail (incl detections[])
- PATCH /scenes/{id} {title?,note?,tags?} → SceneDetail
- DELETE /scenes/{id} → {deleted:true}
- POST /scenes/{id}/retry → 202 SceneDetail (re-enqueue; replaces detections on success only)
- GET /scenes/{id}/image?variant=normalized|annotated → image file
- GET /scenes/{id}/thumbnail → image file
- GET /search?q=&limit&offset&min_confidence&tag&from&to → {query,resolved_category|null,supported:bool,items:[{scene:SceneSummary,detection:Detection|null,match_reason}],total}
- POST /compare {scene_a_id,scene_b_id} → {a:SceneSummary,b:SceneSummary,rows:[{label,count_a,count_b,delta,state:"appeared"|"not_detected_in_b"|"increased"|"decreased"|"unchanged",avg_confidence_a,avg_confidence_b}],summary,caveat}
- PATCH /detections/{id} {display_label?,is_hidden?} → Detection
- GET /insights/summary → {total_scenes,total_detections,scenes_this_week,top_categories:[{label,count}],recent_categories:[{label,last_seen_at}],storage:{total_bytes,library_bytes,thumbnails_bytes,annotated_bytes,models_bytes,backups_bytes},pending_jobs}
- GET /settings → {confidence_threshold,inference_size,model_variant:"nano"|"tiny",theme:"light",reduced_motion:bool,max_upload_mb}
- PATCH /settings (partial, validated) → settings
- POST /backup/export → {filename,size_bytes,created_at} (archive in data/backups; GET /backup/download/{filename} serves it)
- POST /backup/restore (multipart file) → validates manifest/checksums/paths, stages, applies → {restored_scenes}
- POST /storage/cleanup-cache → {removed_bytes} (cache+orphan thumbnails only, never library)
- DELETE /data/all {confirm:"DELETE"} → wipes scenes/files/db rows (settings kept) → {deleted:true}

SceneSummary: {id,title,note,tags[],captured_at,created_at,status:"pending"|"processing"|"completed"|"failed"|"skipped",detection_count,top_labels[],width,height,provider_id,model_name,is_demo}
SceneDetail = SceneSummary + {detections:[Detection],processing_error_code,inference_ms}
Detection: {id,scene_id,class_label,display_label,confidence,x1,y1,x2,y2,is_hidden,is_user_edited}

## Backend module contracts (Python)
- app/core/config.py: Settings dataclass from env (WHEREABOUTS_DATA_DIR, WHEREABOUTS_PROVIDER=fake|yolox, host/port); get_settings()
- app/core/paths.py: DataPaths(root) with dirs library/thumbnails/annotated/cache/backups/models, db_path; ensure(); safe_join(root, rel) raising ValueError on escape; storage_usage()
- app/core/errors.py: ApiError(status,code,message); handler registration helper
- app/db/models.py: SQLAlchemy models Scene,Detection,Tag,SceneTag,ProcessingJob,Setting,SchemaMeta
- app/db/session.py: make_engine(data_dir), session_scope(), init_db() runs migrations (schema v1)
- app/imaging/decode.py: validate_and_normalize(data:bytes,max_mb)->NormalizedImage(pil_image,width,height,sha256,format) raising ApiError 413/415/422; strips EXIF, applies orientation, caps long edge 1920
- app/imaging/thumbnails.py: make_thumbnail(img,path,max_px=480), save_jpeg(img,path,quality)
- app/vision/base.py: DetectionResult dataclass(label,class_id,confidence,x1,y1,x2,y2); ProviderHealth; DetectionProvider protocol (provider_id,name,health(),load(),detect(pil_image,confidence,inference_size)->list[DetectionResult],supported_categories())
- app/vision/categories.py: COCO_CATEGORIES list[80], ALIASES dict
- app/vision/providers/yolox.py: YoloxProvider(paths,variant) real ONNX; app/vision/providers/fake.py: FakeProvider deterministic (tests only)
- app/vision/annotations.py: render_annotated(pil_image,detections)->PIL Image
- app/vision/postprocess.py: validate_detections(list)->list (clamp/drop degenerate)
- app/processing/coordinator.py: ProcessingCoordinator(session_factory,paths,provider_getter,settings_getter) enqueue(scene_id)->bool(queue full False), start()/stop(), queue_depth()
- app/services/*.py: scene_service, search_service, compare_service, backup_service, settings_service, insights (in scene_service or own)
- app/api/routes.py: APIRouter with all endpoints above, thin; app/main.py: create_app() factory + app; CORS only http://127.0.0.1:5173,http://localhost:5173
- Settings persisted in settings table via settings_service with defaults.

## Frontend contract
- Vite proxy /api → http://127.0.0.1:8000. API client src/lib/api.ts typed per above; types src/lib/types.ts.
- Routes: / overview, /capture, /memories, /memories/:id (detail, ?detection=<id> highlight), /compare, /insights, /settings.
- Poll scene status while pending/processing (2s). Camera only on click, stop tracks on unmount/close.
- Copy rules: "last detected in a saved scene", category-level compare caveat visible, no identity/movement claims.
