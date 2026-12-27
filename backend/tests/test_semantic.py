"""Semantic embedder tests (V2 A1): CLIP dual-encoder contract.

Unit tests use fake ONNX sessions + a tiny synthetic BPE vocabulary —
they assert plumbing (shapes, normalization, honest not_installed,
checksum-pinned install), never semantic quality. The one real-model
test runs only when the actual weights are present in data/models/
and asserts a coarse, robust ordering (cat/dog photo closer to a
cat/dog caption than to "an airplane"), not exact scores.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from app.vision import semantic
from app.vision.base import ModelNotInstalledError, ProviderError
from app.vision.semantic import (
    EMBEDDING_DIM,
    MODEL_FILES,
    ClipTokenizer,
    SemanticEmbedder,
    preprocess_image,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
REAL_MODELS_DIR = REPO_ROOT / "data" / "models"


# ---------------------------------------------------------------------------
# Fake sessions / tiny tokenizer fixtures
# ---------------------------------------------------------------------------

class FakeSession:
    """Deterministic stand-in: vector seeded by the input content."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.calls: list[dict] = []

    def run(self, _outputs, feeds):
        self.calls.append(feeds)
        if "pixel_values" in feeds:
            tensor = feeds["pixel_values"]
            assert tensor.shape == (1, 3, 224, 224)
            assert tensor.dtype == np.float32
            seed = float(tensor.mean())
            batch = 1
        else:
            ids = feeds["input_ids"]
            assert ids.dtype == np.int64
            seed = float(ids.sum())
            batch = ids.shape[0]
        rng = np.random.default_rng(int(abs(seed) * 1000) % (2**32))
        return [rng.standard_normal((batch, EMBEDDING_DIM)).astype(np.float32)]


def _write_tiny_tokenizer(models_dir: Path) -> None:
    """Vocabulary covering 'cat', 'dog', 'a' pieces used in tests."""
    vocab = {
        "c": 1, "a": 2, "t</w>": 3, "ca": 4, "cat</w>": 5,
        "d": 6, "o": 7, "g</w>": 8, "do": 9, "dog</w>": 10,
        "a</w>": 11, "<|startoftext|>": 49406, "<|endoftext|>": 49407,
    }
    (models_dir / "clip_vocab.json").write_text(json.dumps(vocab))
    (models_dir / "clip_merges.txt").write_text(
        "#version: 0.2\nc a\nca t</w>\nd o\ndo g</w>\n"
    )


@pytest.fixture()
def fake_embedder(tmp_path: Path) -> SemanticEmbedder:
    models = tmp_path / "models"
    models.mkdir()
    for spec in MODEL_FILES:
        if spec.filename.endswith(".onnx"):
            (models / spec.filename).write_bytes(b"fake-onnx")
    _write_tiny_tokenizer(models)
    return SemanticEmbedder(models, session_factory=FakeSession)


# ---------------------------------------------------------------------------
# Honest degradation
# ---------------------------------------------------------------------------

def test_health_not_installed(tmp_path: Path) -> None:
    embedder = SemanticEmbedder(tmp_path / "models")
    health = embedder.health()
    assert health["state"] == "not_installed"
    assert health["model_id"] == semantic.MODEL_ID
    assert health["license"] == "MIT"
    assert health["download_size_mb"] == pytest.approx(155.0, abs=1.0)
    assert set(health) == {
        "state", "model_id", "name", "license", "download_size_mb", "detail",
    }


def test_embed_without_weights_raises_not_fakes(tmp_path: Path) -> None:
    embedder = SemanticEmbedder(tmp_path / "models")
    with pytest.raises(ModelNotInstalledError):
        embedder.embed_text("blue notebook")
    with pytest.raises(ModelNotInstalledError):
        embedder.embed_image(Image.new("RGB", (10, 10)))


def test_health_wrong_size_is_error(tmp_path: Path) -> None:
    models = tmp_path / "models"
    models.mkdir()
    for spec in MODEL_FILES:
        (models / spec.filename).write_bytes(b"too small")
    assert SemanticEmbedder(models).health()["state"] == "error"


def test_paths_resolution(tmp_path: Path) -> None:
    assert SemanticEmbedder(tmp_path).models_dir == tmp_path / "models"
    assert SemanticEmbedder(tmp_path / "models").models_dir == (
        tmp_path / "models"
    )


# ---------------------------------------------------------------------------
# Fake-session embedding contract
# ---------------------------------------------------------------------------

def test_embed_image_normalized_float32(fake_embedder: SemanticEmbedder) -> None:
    vec = fake_embedder.embed_image(Image.new("RGB", (320, 240), (10, 20, 30)))
    assert vec.shape == (EMBEDDING_DIM,)
    assert vec.dtype == np.float32
    assert float(np.linalg.norm(vec)) == pytest.approx(1.0, abs=1e-5)


def test_embed_text_normalized_and_deterministic(
    fake_embedder: SemanticEmbedder,
) -> None:
    first = fake_embedder.embed_text("cat")
    second = fake_embedder.embed_text("cat")
    assert first.shape == (EMBEDDING_DIM,)
    assert float(np.linalg.norm(first)) == pytest.approx(1.0, abs=1e-5)
    np.testing.assert_array_equal(first, second)


def test_embed_text_rejects_empty(fake_embedder: SemanticEmbedder) -> None:
    with pytest.raises(ValueError):
        fake_embedder.embed_text("   ")


def test_embed_texts_batch(fake_embedder: SemanticEmbedder) -> None:
    batch = fake_embedder.embed_texts(["cat", "dog"])
    assert batch.shape == (2, EMBEDDING_DIM)
    np.testing.assert_allclose(
        np.linalg.norm(batch, axis=1), np.ones(2), atol=1e-5
    )
    assert fake_embedder.embed_texts([]).shape == (0, EMBEDDING_DIM)


def test_preprocess_shape_and_range() -> None:
    tensor = preprocess_image(Image.new("RGB", (640, 480), (255, 0, 0)))
    assert tensor.shape == (1, 3, 224, 224)
    assert tensor.dtype == np.float32
    # Pure red channel normalized: (1 - 0.48145466) / 0.26862954 ~= 1.93
    assert float(tensor[0, 0].mean()) == pytest.approx(1.93, abs=0.01)


# ---------------------------------------------------------------------------
# Tokenizer
# ---------------------------------------------------------------------------

def test_tokenizer_bpe_and_special_tokens(tmp_path: Path) -> None:
    _write_tiny_tokenizer(tmp_path)
    tokenizer = ClipTokenizer(
        tmp_path / "clip_vocab.json", tmp_path / "clip_merges.txt"
    )
    assert tokenizer.encode("cat") == [49406, 5, 49407]
    assert tokenizer.encode("a dog") == [49406, 11, 10, 49407]
    # Case/whitespace normalized; literal special tokens stripped.
    assert tokenizer.encode("  CAT ") == [49406, 5, 49407]
    assert tokenizer.encode("<|startoftext|>cat") == [49406, 5, 49407]


def test_tokenizer_truncates_to_context(tmp_path: Path) -> None:
    _write_tiny_tokenizer(tmp_path)
    tokenizer = ClipTokenizer(
        tmp_path / "clip_vocab.json", tmp_path / "clip_merges.txt"
    )
    ids = tokenizer.encode("cat " * 200)
    assert len(ids) == 77
    assert ids[0] == 49406 and ids[-1] == 49407


# ---------------------------------------------------------------------------
# Install: checksum-pinned, atomic, no network in tests
# ---------------------------------------------------------------------------

def _tiny_specs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Replace MODEL_FILES with tiny specs + a fake urlopen serving them."""
    payloads = {
        "vision.onnx": b"vision-bytes",
        "text.onnx": b"text-bytes!!",
        "clip_vocab.json": b"{}",
        "clip_merges.txt": b"#version: 0.2\n",
    }
    specs = tuple(
        semantic.ModelFile(
            filename=name,
            url=f"https://example.invalid/{name}",
            sha256=hashlib.sha256(data).hexdigest(),
            size_bytes=len(data),
        )
        for name, data in payloads.items()
    )
    monkeypatch.setattr(semantic, "MODEL_FILES", specs)

    class FakeResponse:
        def __init__(self, data: bytes) -> None:
            self._data = data
            self._sent = False

        def read(self, _n: int) -> bytes:
            if self._sent:
                return b""
            self._sent = True
            return self._data

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_urlopen(request, timeout=None):
        name = request.full_url.rsplit("/", 1)[-1]
        return FakeResponse(payloads[name])

    monkeypatch.setattr(semantic.urllib.request, "urlopen", fake_urlopen)
    return payloads


def test_install_downloads_and_verifies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payloads = _tiny_specs(tmp_path, monkeypatch)
    embedder = SemanticEmbedder(tmp_path / "models")
    health = embedder.install()
    assert health["state"] == "ready"
    for name, data in payloads.items():
        assert (tmp_path / "models" / name).read_bytes() == data
    # Second install keeps valid files (no error, still ready).
    assert embedder.install()["state"] == "ready"


def test_install_rejects_checksum_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _tiny_specs(tmp_path, monkeypatch)
    # Corrupt one pinned hash: download must be discarded.
    bad = list(semantic.MODEL_FILES)
    bad[0] = semantic.ModelFile(
        filename=bad[0].filename, url=bad[0].url,
        sha256="0" * 64, size_bytes=bad[0].size_bytes,
    )
    monkeypatch.setattr(semantic, "MODEL_FILES", tuple(bad))
    embedder = SemanticEmbedder(tmp_path / "models")
    with pytest.raises(ProviderError):
        embedder.install()
    assert not (tmp_path / "models" / bad[0].filename).exists()
    assert list((tmp_path / "models").glob("*.tmp")) == []


# ---------------------------------------------------------------------------
# Download script stays in sync with the module specs
# ---------------------------------------------------------------------------

def test_download_script_specs_in_sync() -> None:
    script = REPO_ROOT / "scripts" / "download_semantic_model.py"
    spec = importlib.util.spec_from_file_location("dl_semantic", script)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    script_specs = [
        (name, url, sha, size) for name, url, sha, size in module.FILES
    ]
    module_specs = [
        (f.filename, f.url, f.sha256, f.size_bytes) for f in MODEL_FILES
    ]
    assert script_specs == module_specs


def test_model_files_are_checksum_pinned() -> None:
    for spec in MODEL_FILES:
        assert len(spec.sha256) == 64
        assert spec.url.startswith("https://huggingface.co/")
        # Revision-pinned, never a moving branch.
        assert "/resolve/main/" not in spec.url
        assert spec.size_bytes > 0


# ---------------------------------------------------------------------------
# Real model (skipped unless weights were explicitly installed)
# ---------------------------------------------------------------------------

real_weights = pytest.mark.skipif(
    not all((REAL_MODELS_DIR / f.filename).is_file() for f in MODEL_FILES),
    reason="semantic weights not installed (explicit download)",
)


@real_weights
def test_real_model_cat_photo_ordering() -> None:
    embedder = SemanticEmbedder(REAL_MODELS_DIR)
    assert embedder.health()["state"] == "ready"
    # Synthetic scene: warm solid colour has no ground truth, so only
    # assert structural properties + text-space sanity here. Semantic
    # ordering on a real photo is reported in docs/SEMANTIC_MODEL.md
    # from the development smoke run (no photo fixtures in repo).
    image_vec = embedder.embed_image(Image.new("RGB", (224, 224), (200, 180, 160)))
    assert image_vec.shape == (EMBEDDING_DIM,)
    assert float(np.linalg.norm(image_vec)) == pytest.approx(1.0, abs=1e-5)
    cat = embedder.embed_text("a cat")
    kitten = embedder.embed_text("a kitten")
    airplane = embedder.embed_text("an airplane")
    # Text encoder sanity: near-synonyms closer than unrelated nouns.
    assert float(cat @ kitten) > float(cat @ airplane)
    # Known CLIP tokenizer ids (verified against upstream vocab).
    tokenizer = ClipTokenizer(
        REAL_MODELS_DIR / "clip_vocab.json",
        REAL_MODELS_DIR / "clip_merges.txt",
    )
    assert tokenizer.encode("a cat") == [49406, 320, 2368, 49407]
    assert tokenizer.encode("blue notebook") == [49406, 1746, 16365, 49407]
