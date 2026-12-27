"""Persisted user settings.

Stored one row per key in the ``settings`` table, value JSON-encoded
(``app.db.models.Setting``).  Defaults are the frozen contract values;
every write is range-validated here so no caller can persist a value
the worker/UI cannot honour.

Signatures are intentionally flexible for the parallel-built main:
``get_settings_dict(session)`` (what ``app.main``'s settings getter
calls), ``get_settings_dict(state)`` and ``get_settings_dict()`` all
work; the same applies to :func:`update_settings`.
"""

from __future__ import annotations

import json
from typing import Any

from . import api_error, open_session

__all__ = [
    "DEFAULT_SETTINGS",
    "resolve_embedder",
    "embedder_ready",
    "semantic_active",
    "get_settings_dict",
    "get_all_settings",
    "load_settings",
    "get_settings",
    "update_settings",
    "validate_settings_patch",
]

DEFAULT_SETTINGS: dict[str, Any] = {
    "confidence_threshold": 0.35,
    "inference_size": 416,
    "model_variant": "nano",
    # Default ON, but semantic search/embedding is only *active* when
    # the CLIP model is installed and ready (see semantic_active);
    # until then this toggle has no effect and nothing is downloaded.
    "semantic_enabled": True,
    "theme": "light",
    "reduced_motion": False,
    "max_upload_mb": 25,
}

_ALLOWED_INFERENCE_SIZES = (320, 416, 512, 640)


def _coerce(key: str, value: Any) -> Any:
    """Validate + coerce one setting; raise ApiError 422 on bad input."""
    def bad(message: str) -> Exception:
        return api_error(422, "validation_error", message)

    if key == "confidence_threshold":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise bad("confidence_threshold must be a number between 0.05 and 0.95.")
        value = float(value)
        if not 0.05 <= value <= 0.95:
            raise bad("confidence_threshold must be between 0.05 and 0.95.")
        return round(value, 4)
    if key == "inference_size":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise bad("inference_size must be one of 320, 416, 512, 640.")
        ivalue = int(value)
        if ivalue != value or ivalue not in _ALLOWED_INFERENCE_SIZES:
            raise bad("inference_size must be one of 320, 416, 512, 640.")
        return ivalue
    if key == "model_variant":
        if value not in ("nano", "tiny", "small"):
            raise bad("model_variant must be 'nano', 'tiny' or 'small'.")
        return value
    if key == "semantic_enabled":
        if not isinstance(value, bool):
            raise bad("semantic_enabled must be true or false.")
        return value
    if key == "theme":
        if value not in ("light", "dark"):
            raise bad("theme must be 'light' or 'dark'.")
        return value
    if key == "reduced_motion":
        if not isinstance(value, bool):
            raise bad("reduced_motion must be true or false.")
        return value
    if key == "max_upload_mb":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise bad("max_upload_mb must be an integer between 1 and 100.")
        ivalue = int(value)
        if ivalue != value or not 1 <= ivalue <= 100:
            raise bad("max_upload_mb must be between 1 and 100.")
        return ivalue
    raise bad(f"Unknown setting: {key}.")


def validate_settings_patch(patch: Any) -> dict[str, Any]:
    """Validate a partial settings patch; returns coerced values only."""
    if patch is None:
        return {}
    if hasattr(patch, "model_dump"):
        patch = patch.model_dump(exclude_unset=True)
    if not isinstance(patch, dict):
        raise api_error(422, "validation_error", "Settings update must be an object.")
    cleaned: dict[str, Any] = {}
    for key, value in patch.items():
        if value is None:
            continue  # partial update: null means "leave unchanged"
        cleaned[key] = _coerce(str(key), value)
    return cleaned


def _read_all(session: Any) -> dict[str, Any]:
    from app.db.models import Setting

    merged = dict(DEFAULT_SETTINGS)
    try:
        rows = session.query(Setting).all()
    except Exception:
        return merged
    for row in rows:
        key = getattr(row, "key", None)
        if key not in DEFAULT_SETTINGS:
            continue
        raw = getattr(row, "value", None)
        try:
            value = json.loads(raw) if isinstance(raw, str) else raw
        except (ValueError, TypeError):
            continue
        try:
            merged[key] = _coerce(key, value)
        except Exception:
            continue  # corrupt persisted value -> contract default wins
    return merged


def get_settings_dict(session_or_state: Any = None) -> dict[str, Any]:
    """Return the full settings dict (defaults + persisted overrides)."""
    if session_or_state is None:
        # Process-global factory installed by init_db() (main's path).
        try:
            from app.db.session import session_scope

            with session_scope() as session:
                return _read_all(session)
        except Exception:
            return dict(DEFAULT_SETTINGS)
    if hasattr(session_or_state, "add"):  # a live Session
        return _read_all(session_or_state)
    with open_session(session_or_state) as session:
        return _read_all(session)


# Aliases probed by app.main's settings getter / other callers.
get_all_settings = get_settings_dict
load_settings = get_settings_dict
get_settings = get_settings_dict


def update_settings(state_or_session: Any, patch: Any) -> dict[str, Any]:
    """Validate, persist and return the full settings dict.

    When handed an :class:`~app.services.AppState` and the model
    variant changed, the live provider is switched in place when it
    supports it (YOLOX ``_switch_variant``) so the coordinator —
    which may hold main's cached provider getter — sees the change
    immediately; otherwise a fresh provider replaces ``state.provider``.
    Switching variant never downloads weights: if the new variant is
    not installed, health honestly reports ``not_installed``.
    """
    cleaned = validate_settings_patch(patch)
    state = state_or_session if hasattr(state_or_session, "session_factory") else None

    def _apply(session: Any) -> dict[str, Any]:
        from app.db.models import Setting

        for key, value in cleaned.items():
            row = session.get(Setting, key)
            encoded = json.dumps(value)
            if row is None:
                session.add(Setting(key=key, value=encoded))
            else:
                row.value = encoded
        session.flush()
        return _read_all(session)

    if hasattr(state_or_session, "add"):
        result = _apply(state_or_session)
    else:
        with open_session(state_or_session) as session:
            result = _apply(session)

    if state is not None and "model_variant" in cleaned:
        _switch_provider_variant(state, cleaned["model_variant"])
    return result


def _switch_provider_variant(state: Any, variant: str) -> None:
    try:
        provider = state.provider
    except Exception:
        provider = None
    if provider is None:
        return
    if getattr(provider, "provider_id", None) == "fake":
        return  # tests-only provider has no variants
    if getattr(provider, "variant", None) == variant:
        return
    switch = getattr(provider, "_switch_variant", None)
    if callable(switch):
        try:
            switch(variant)
            return
        except Exception:
            pass
    try:
        from . import build_provider

        state.provider = build_provider(state.config, state.paths, variant=variant)
    except Exception:
        pass  # persisted setting still applies on next startup


# ---------------------------------------------------------------------------
# Semantic embedder access (V2)
#
# The embedder object lives on ``app.state.semantic_embedder`` (set by
# main) and is mirrored onto AppState by the routes layer as
# ``state.semantic_embedder``; a zero-arg ``semantic_getter`` /
# ``embedder_getter`` callable is also honoured.  It is deliberately
# not an AppState field (that dataclass is owned elsewhere), so all
# access goes through these helpers.
# ---------------------------------------------------------------------------

def resolve_embedder(state: Any) -> Any:
    """Return the semantic embedder attached to ``state``, or None."""
    embedder = getattr(state, "semantic_embedder", None)
    if embedder is not None:
        return embedder
    for name in ("semantic_getter", "embedder_getter"):
        getter = getattr(state, name, None)
        if callable(getter):
            try:
                embedder = getter()
            except Exception:
                embedder = None
            if embedder is not None:
                return embedder
    return None


def embedder_ready(embedder: Any) -> bool:
    """True when the embedder reports ready (or has no health check).

    A test double with only embed_image/embed_text counts as ready;
    the real SemanticEmbedder reports ``not_installed`` until its
    weights are downloaded, which keeps semantic features honestly
    inactive before the explicit install step.
    """
    if embedder is None:
        return False
    health = getattr(embedder, "health", None)
    if not callable(health):
        return callable(getattr(embedder, "embed_text", None))
    try:
        result = health()
    except Exception:
        return False
    state_value = result.get("state") if isinstance(result, dict) \
        else getattr(result, "state", None)
    return state_value == "ready"


def semantic_active(state: Any) -> Any:
    """Return the embedder if semantic features are on *and* ready.

    ``semantic_enabled`` defaults to True, but activation also
    requires the model to be installed/ready, so a fresh install
    behaves exactly like v1 until the user installs the semantic
    model.  Returns ``None`` when inactive (disabled, absent, or
    not installed) — callers must then not fabricate semantic hits.
    """
    try:
        settings = get_settings_dict(state)
    except Exception:
        settings = dict(DEFAULT_SETTINGS)
    if not settings.get("semantic_enabled", True):
        return None
    embedder = resolve_embedder(state)
    return embedder if embedder_ready(embedder) else None
