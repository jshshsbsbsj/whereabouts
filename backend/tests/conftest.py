"""Shared fixtures/helpers for the WHEREABOUTS backend test suite.

Isolation model: every test that uses ``client`` gets a brand-new app
bound to a fresh temporary data directory with the deterministic fake
provider (``WHEREABOUTS_PROVIDER=fake`` semantics, passed explicitly via
``Settings`` so a stray environment can never point a test at the real
``data/`` directory or the real model). The worker thread started by the
app lifespan is stopped when the ``TestClient`` context exits.

The fake provider always reports ``book`` (0.92) and ``cup`` (0.88);
tests assert against that known output and never present it as a real
detection. The one real-model test lives in ``test_vision_contract.py``
and is skipped when the weights are absent.
"""

from __future__ import annotations

import io
import os
import time
from pathlib import Path
from typing import Any, Callable

import pytest
from PIL import Image

# Fake provider is tests-only; make that explicit before any app import
# could read the environment (module-level ``app = create_app()``).
os.environ.setdefault("WHEREABOUTS_PROVIDER", "fake")

API = "/api/v1"

# Repository root (backend/tests/conftest.py -> parents[2]).
REPO_ROOT = Path(__file__).resolve().parents[2]
MODEL_PATH = REPO_ROOT / "data" / "models" / "yolox_nano.onnx"


# ---------------------------------------------------------------------------
# Image factories
# ---------------------------------------------------------------------------

def make_image_bytes(
    fmt: str = "JPEG",
    size: tuple[int, int] = (320, 240),
    color: tuple[int, ...] = (200, 180, 160),
    **save_kwargs: Any,
) -> bytes:
    """Encode a solid-colour synthetic image (no real photos in tests)."""
    mode = "RGBA" if len(color) == 4 else "RGB"
    buffer = io.BytesIO()
    Image.new(mode, size, color).save(buffer, format=fmt, **save_kwargs)
    return buffer.getvalue()


def jpeg_bytes(size: tuple[int, int] = (320, 240), **kwargs: Any) -> bytes:
    return make_image_bytes("JPEG", size=size, **kwargs)


# ---------------------------------------------------------------------------
# App / client fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def data_dir(tmp_path: Path) -> Path:
    """Fresh, empty data directory for one test (app creates layout)."""
    return tmp_path / "data"


@pytest.fixture()
def app(data_dir: Path, monkeypatch: pytest.MonkeyPatch):
    """A WHEREABOUTS app on ``data_dir`` with the fake provider."""
    monkeypatch.setenv("WHEREABOUTS_PROVIDER", "fake")
    monkeypatch.setenv("WHEREABOUTS_DATA_DIR", str(data_dir))
    from app.core.config import Settings, get_settings
    from app.main import create_app

    get_settings.cache_clear()
    application = create_app(Settings(data_dir=data_dir, provider="fake"))
    yield application
    get_settings.cache_clear()


@pytest.fixture()
def client(app):
    """TestClient with lifespan running (DB init + worker thread)."""
    from fastapi.testclient import TestClient

    with TestClient(app) as test_client:
        yield test_client


# ---------------------------------------------------------------------------
# Scene helpers (fixtures returning callables bound to the test client)
# ---------------------------------------------------------------------------

def wait_for_status(
    client,
    scene_id: str,
    statuses: tuple[str, ...] = ("completed", "failed"),
    timeout: float = 15.0,
) -> dict[str, Any]:
    """Poll a scene until it reaches one of ``statuses`` (or time out)."""
    deadline = time.monotonic() + timeout
    last: dict[str, Any] = {}
    while time.monotonic() < deadline:
        response = client.get(f"{API}/scenes/{scene_id}")
        assert response.status_code == 200, response.text
        last = response.json()
        if last["status"] in statuses:
            return last
        time.sleep(0.05)
    raise AssertionError(
        f"scene {scene_id} stuck at {last.get('status')!r} after {timeout}s"
    )


@pytest.fixture()
def upload_scene(client) -> Callable[..., dict[str, Any]]:
    """Upload one synthetic scene; returns the 202 SceneDetail payload."""

    def _upload(
        raw: bytes | None = None,
        filename: str = "scene.jpg",
        content_type: str = "image/jpeg",
        **form: Any,
    ) -> dict[str, Any]:
        response = client.post(
            f"{API}/scenes",
            files={"file": (filename, raw if raw is not None else jpeg_bytes(),
                            content_type)},
            data=form,
        )
        assert response.status_code == 202, response.text
        return response.json()

    return _upload


@pytest.fixture()
def completed_scene(client, upload_scene) -> Callable[..., dict[str, Any]]:
    """Upload a scene and wait for fake-provider processing to finish."""

    def _completed(**kwargs: Any) -> dict[str, Any]:
        created = upload_scene(**kwargs)
        detail = wait_for_status(client, created["id"])
        assert detail["status"] == "completed", detail
        return detail

    return _completed


# ---------------------------------------------------------------------------
# Assertion helpers
# ---------------------------------------------------------------------------

def assert_error(response, status: int, code: str | None = None) -> dict[str, Any]:
    """Assert the frozen structured-error shape ``{"error": {...}}``."""
    assert response.status_code == status, (
        f"expected {status}, got {response.status_code}: {response.text[:300]}"
    )
    payload = response.json()
    assert set(payload) == {"error"}, payload
    error = payload["error"]
    assert isinstance(error["code"], str) and error["code"]
    assert isinstance(error["message"], str) and error["message"]
    if code is not None:
        assert error["code"] == code, payload
    return payload


def assert_no_abs_paths(payload: Any, *forbidden_roots: Path | str) -> None:
    """No string in ``payload`` may leak an absolute filesystem path."""
    needles = [str(root) for root in forbidden_roots if str(root)]
    needles += ["/home/", "/tmp/", "/etc/", "C:\\", "\\\\"]

    def walk(value: Any, where: str) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                walk(item, f"{where}.{key}")
        elif isinstance(value, (list, tuple)):
            for index, item in enumerate(value):
                walk(item, f"{where}[{index}]")
        elif isinstance(value, str):
            for needle in needles:
                assert needle not in value, (
                    f"absolute path leaked at {where}: {value!r}"
                )

    walk(payload, "$")
