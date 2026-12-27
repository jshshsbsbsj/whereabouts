"""Local semantic (CLIP-style) embeddings for natural-language search.

Model: OpenAI CLIP ViT-B/32, dynamically quantized ONNX dual encoder
(separate vision/text graphs), MIT-licensed code *and* weights.
Weights are never committed; they are downloaded only on explicit user
action via :meth:`SemanticEmbedder.install` (or
``scripts/download_semantic_model.py``) into ``data/models/`` and
verified against pinned SHA-256 checksums before being moved into
place. See ``docs/SEMANTIC_MODEL.md`` for license evidence, measured
CPU timings, and why a true open-vocabulary detector (OWL-ViT /
Grounding DINO) was rejected on this hardware class.

What this is and is not:

- ``embed_image`` / ``embed_text`` return L2-normalized 512-d float32
  vectors in a shared space, so cosine similarity is a plain dot
  product. It powers "visually similar to <query>" ranking over
  whole scenes and detection crops.
- It is **not** a detector: it produces no boxes and cannot confirm
  that a named object is present. Similarity is not identity and not
  presence; callers must word results accordingly.
- If the weights are absent, :meth:`health` reports ``not_installed``
  and embedding raises :class:`ModelNotInstalledError`. There is no
  silent fallback and no fabricated embedding.

Only numpy + Pillow + onnxruntime are used (already pinned deps). The
CLIP byte-pair tokenizer is implemented here in pure Python from the
downloaded ``vocab.json`` / ``merges.txt`` so no ``transformers`` /
``tokenizers`` dependency is needed.
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import threading
import urllib.request
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Sequence

import numpy as np
from PIL import Image

from .base import ModelNotInstalledError, ProviderError

MODEL_ID = "clip-vit-base-patch32-quantized"
MODEL_NAME = "CLIP ViT-B/32 (quantized ONNX)"
MODEL_LICENSE = "MIT"
EMBEDDING_DIM = 512
IMAGE_SIZE = 224
CONTEXT_LENGTH = 77

# Pinned upstream revision (Xenova/clip-vit-base-patch32, an ONNX
# conversion of openai/clip-vit-base-patch32; both MIT). Pinning the
# revision + SHA-256 means install() can never silently fetch
# different bytes than the ones verified during development.
_HF_REVISION = "6b7c523703ae26e39be4b03774966f8571c7f523"
_HF_BASE = (
    "https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/"
    f"{_HF_REVISION}"
)

# CLIP preprocessing constants (preprocessor_config.json upstream).
_IMAGE_MEAN = np.array([0.48145466, 0.4578275, 0.40821073], dtype=np.float32)
_IMAGE_STD = np.array([0.26862954, 0.26130258, 0.27577711], dtype=np.float32)

_SOT_ID = 49406  # <|startoftext|>
_EOT_ID = 49407  # <|endoftext|>


@dataclass(frozen=True)
class ModelFile:
    """One downloadable artifact, checksum-pinned."""

    filename: str  # local name under data/models/
    url: str
    sha256: str
    size_bytes: int


MODEL_FILES: tuple[ModelFile, ...] = (
    ModelFile(
        filename="clip_vit_b32_vision_quantized.onnx",
        url=f"{_HF_BASE}/onnx/vision_model_quantized.onnx",
        sha256="583fd1110a514667812fee7d684952aaf82a99b959760c8d7dca7e0ab9839299",
        size_bytes=89_117_001,
    ),
    ModelFile(
        filename="clip_vit_b32_text_quantized.onnx",
        url=f"{_HF_BASE}/onnx/text_model_quantized.onnx",
        sha256="73baab855d406190da9faa498cfedf65f15cf309f4cc7385b7b032e6d08e5c3a",
        size_bytes=64_504_507,
    ),
    ModelFile(
        filename="clip_vocab.json",
        url=f"{_HF_BASE}/vocab.json",
        sha256="5047b556ce86ccaf6aa22b3ffccfc52d391ea4accdab9c2f2407da5b742d4363",
        size_bytes=862_328,
    ),
    ModelFile(
        filename="clip_merges.txt",
        url=f"{_HF_BASE}/merges.txt",
        sha256="9fd691f7c8039210e0fced15865466c65820d09b63988b0174bfe25de299051a",
        size_bytes=524_619,
    ),
)

DOWNLOAD_SIZE_MB = round(sum(f.size_bytes for f in MODEL_FILES) / 1e6, 1)



def _resolve_models_dir(paths: Any) -> Path:
    """Accept a DataPaths-like object, a data root, or a models dir.

    Mirrors ``providers/yolox.py`` so the coordinator can pass the same
    ``paths`` object to both.
    """
    if paths is None:
        return Path("data") / "models"
    if isinstance(paths, (str, Path)):
        path = Path(paths)
        return path if path.name == "models" else path / "models"
    models = getattr(paths, "models", None)
    if models is not None:
        return Path(models)
    root = getattr(paths, "root", None)
    if root is not None:
        return Path(root) / "models"
    path = Path(paths)
    return path if path.name == "models" else path / "models"


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _normalize(vector: np.ndarray) -> np.ndarray:
    vec = np.asarray(vector, dtype=np.float32).reshape(-1)
    if vec.shape != (EMBEDDING_DIM,):
        raise ProviderError(
            f"Unexpected embedding shape {vec.shape}; "
            f"expected ({EMBEDDING_DIM},)"
        )
    norm = float(np.linalg.norm(vec))
    if not np.isfinite(norm) or norm == 0.0:
        raise ProviderError("Model returned a zero/non-finite embedding")
    return np.ascontiguousarray(vec / norm, dtype=np.float32)


# ---------------------------------------------------------------------------
# CLIP BPE tokenizer (pure Python; algorithm follows OpenAI's MIT CLIP
# tokenizer: byte-level BPE over a GPT-2-style unicode byte alphabet).
# ---------------------------------------------------------------------------

def _bytes_to_unicode() -> dict[int, str]:
    printable = (
        list(range(ord("!"), ord("~") + 1))
        + list(range(ord("¡"), ord("¬") + 1))
        + list(range(ord("®"), ord("ÿ") + 1))
    )
    chars = printable[:]
    offset = 0
    for byte in range(256):
        if byte not in printable:
            printable.append(byte)
            chars.append(256 + offset)
            offset += 1
    return dict(zip(printable, (chr(c) for c in chars)))


_TOKEN_PATTERN = re.compile(
    r"'s|'t|'re|'ve|'m|'ll|'d|[\w]+|[^\s\w]+", re.UNICODE
)
_SPECIAL_TOKENS = ("<|startoftext|>", "<|endoftext|>")


class ClipTokenizer:
    """Byte-pair tokenizer for CLIP text queries (context length 77)."""

    def __init__(self, vocab_path: Path, merges_path: Path) -> None:
        with vocab_path.open(encoding="utf-8") as fh:
            self._vocab: dict[str, int] = json.load(fh)
        merges_text = merges_path.read_text(encoding="utf-8")
        merges = [
            tuple(line.split())
            for line in merges_text.split("\n")[1:]
            if line.strip()
        ]
        self._ranks = {pair: i for i, pair in enumerate(merges)}
        self._byte_encoder = _bytes_to_unicode()
        self._cache: dict[str, str] = {}
        self._cache_lock = threading.Lock()

    def _bpe(self, token: str) -> str:
        with self._cache_lock:
            cached = self._cache.get(token)
        if cached is not None:
            return cached
        word = tuple(token[:-1]) + (token[-1] + "</w>",)
        if len(word) > 1:
            pairs = set(zip(word, word[1:]))
            while True:
                bigram = min(
                    pairs, key=lambda p: self._ranks.get(p, float("inf"))
                )
                if bigram not in self._ranks:
                    break
                first, second = bigram
                merged: list[str] = []
                i = 0
                while i < len(word):
                    try:
                        j = word.index(first, i)
                    except ValueError:
                        merged.extend(word[i:])
                        break
                    merged.extend(word[i:j])
                    i = j
                    if (
                        word[i] == first
                        and i < len(word) - 1
                        and word[i + 1] == second
                    ):
                        merged.append(first + second)
                        i += 2
                    else:
                        merged.append(word[i])
                        i += 1
                word = tuple(merged)
                if len(word) == 1:
                    break
                pairs = set(zip(word, word[1:]))
        result = " ".join(word)
        with self._cache_lock:
            self._cache[token] = result
        return result

    def encode(self, text: str) -> list[int]:
        """Token ids for ``text`` wrapped in SOT/EOT, truncated to 77.

        Literal special-token strings in user input are stripped rather
        than honoured, so a query cannot inject control tokens.
        """
        cleaned = text
        for special in _SPECIAL_TOKENS:
            cleaned = cleaned.replace(special, " ")
        cleaned = re.sub(
            r"\s+", " ", html.unescape(html.unescape(cleaned)).strip().lower()
        )
        ids: list[int] = []
        for token in _TOKEN_PATTERN.findall(cleaned):
            encoded = "".join(
                self._byte_encoder[b] for b in token.encode("utf-8")
            )
            for piece in self._bpe(encoded).split(" "):
                piece_id = self._vocab.get(piece)
                if piece_id is None:  # pragma: no cover - vocab is complete
                    raise ProviderError(
                        f"Tokenizer vocabulary is missing piece {piece!r}; "
                        "reinstall the semantic model."
                    )
                ids.append(piece_id)
        # Keep room for SOT + EOT; long queries truncate honestly
        # instead of failing (CLIP's fixed 77-token context).
        ids = ids[: CONTEXT_LENGTH - 2]
        return [_SOT_ID, *ids, _EOT_ID]


def preprocess_image(pil_image: Image.Image) -> np.ndarray:
    """CLIP preprocessing: resize shortest edge to 224, center-crop,
    rescale to 0..1, normalize with CLIP mean/std, NCHW float32."""
    image = pil_image.convert("RGB")
    width, height = image.size
    if width == 0 or height == 0:
        raise ValueError("Cannot embed an empty image")
    scale = IMAGE_SIZE / min(width, height)
    resized = image.resize(
        (max(IMAGE_SIZE, round(width * scale)),
         max(IMAGE_SIZE, round(height * scale))),
        Image.BICUBIC,
    )
    rw, rh = resized.size
    left = (rw - IMAGE_SIZE) // 2
    top = (rh - IMAGE_SIZE) // 2
    cropped = resized.crop((left, top, left + IMAGE_SIZE, top + IMAGE_SIZE))
    array = np.asarray(cropped, dtype=np.float32) / 255.0
    array = (array - _IMAGE_MEAN) / _IMAGE_STD
    return np.ascontiguousarray(array.transpose(2, 0, 1)[None])


class SemanticEmbedder:
    """CLIP ViT-B/32 dual encoder via ONNX Runtime on CPU.

    Lazy, thread-safe loading: sessions and tokenizer load once on
    first use. ``health()`` never downloads or loads. ``install()`` is
    the explicit download action. ``session_factory`` exists for tests
    (inject fake ONNX sessions); production code leaves it ``None``.
    """

    model_id = MODEL_ID
    name = MODEL_NAME
    license = MODEL_LICENSE
    embedding_dim = EMBEDDING_DIM
    download_size_mb = DOWNLOAD_SIZE_MB

    def __init__(
        self,
        paths: Any = None,
        session_factory: Callable[[Path], Any] | None = None,
    ) -> None:
        self._models_dir = _resolve_models_dir(paths)
        self._session_factory = session_factory
        self._vision_session: Any = None
        self._text_session: Any = None
        self._tokenizer: ClipTokenizer | None = None
        self._load_error: str | None = None
        self._lock = threading.Lock()

    # -- paths ---------------------------------------------------------
    def _path(self, spec: ModelFile) -> Path:
        return self._models_dir / spec.filename

    @property
    def models_dir(self) -> Path:
        return self._models_dir

    # -- health ---------------------------------------------------------
    def health(self) -> dict:
        """Status dict matching GET /semantic/status (docs/API.md)."""
        base = {
            "model_id": self.model_id,
            "name": self.name,
            "license": self.license,
            "download_size_mb": self.download_size_mb,
        }
        if self._vision_session is not None and self._text_session is not None:
            return {**base, "state": "ready",
                    "detail": "Model loaded and ready."}
        if self._load_error:
            return {**base, "state": "error", "detail": self._load_error}
        missing = [f.filename for f in MODEL_FILES
                   if not self._path(f).is_file()]
        if missing:
            return {
                **base,
                "state": "not_installed",
                "detail": (
                    f"{self.name} weights are not downloaded yet "
                    f"(~{self.download_size_mb:.0f} MB, {self.license}). "
                    "Install the semantic model to enable "
                    "natural-language search."
                ),
            }
        wrong_size = [
            f.filename for f in MODEL_FILES
            if self._path(f).stat().st_size != f.size_bytes
        ]
        if wrong_size:
            return {
                **base,
                "state": "error",
                "detail": (
                    "Semantic model file(s) have unexpected size "
                    f"({', '.join(wrong_size)}); reinstall the model."
                ),
            }
        return {**base, "state": "ready",
                "detail": "Model files present; they load on first use."}

    # -- loading ---------------------------------------------------------
    def _make_session(self, path: Path) -> Any:
        if self._session_factory is not None:
            return self._session_factory(path)
        import onnxruntime as ort

        options = ort.SessionOptions()
        options.intra_op_num_threads = min(4, os.cpu_count() or 1)
        options.inter_op_num_threads = 1
        return ort.InferenceSession(
            str(path),
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )

    def load(self) -> None:
        """Load tokenizer + both sessions once (idempotent)."""
        if self._vision_session is not None:
            return
        with self._lock:
            if self._vision_session is not None:
                return
            missing = [f.filename for f in MODEL_FILES
                       if not self._path(f).is_file()]
            if missing:
                raise ModelNotInstalledError(
                    f"{self.name} weights not found "
                    f"({', '.join(missing)}); install the semantic "
                    "model first."
                )
            try:
                vision_spec, text_spec, vocab_spec, merges_spec = MODEL_FILES
                tokenizer = ClipTokenizer(
                    self._path(vocab_spec), self._path(merges_spec)
                )
                vision = self._make_session(self._path(vision_spec))
                text = self._make_session(self._path(text_spec))
            except Exception as exc:
                self._load_error = (
                    f"Failed to load {self.name} weights: {exc}"
                )
                raise ProviderError(self._load_error) from exc
            self._tokenizer = tokenizer
            self._vision_session = vision
            self._text_session = text
            self._load_error = None

    # -- install ---------------------------------------------------------
    def _is_valid_file(self, path: Path, spec: ModelFile) -> bool:
        return (
            path.is_file()
            and path.stat().st_size == spec.size_bytes
            and _sha256_file(path) == spec.sha256
        )

    def install(self) -> dict:
        """Download + checksum-verify all model files (explicit action).

        Already-valid files are kept (no re-download). Each download
        lands in a temp file in the models directory, is verified
        (exact size + pinned SHA-256), then atomically moved into
        place. On failure the temp file is removed and any existing
        valid files are left untouched. Returns :meth:`health`.
        """
        with self._lock:
            self._models_dir.mkdir(parents=True, exist_ok=True)
            for spec in MODEL_FILES:
                destination = self._path(spec)
                if self._is_valid_file(destination, spec):
                    continue
                tmp_path = self._models_dir / (
                    f".{spec.filename}.{uuid.uuid4().hex}.tmp"
                )
                try:
                    request = urllib.request.Request(
                        spec.url, headers={"User-Agent": "WHEREABOUTS/0.1"}
                    )
                    with urllib.request.urlopen(
                        request, timeout=300
                    ) as response, tmp_path.open("wb") as out:
                        while True:
                            chunk = response.read(1024 * 1024)
                            if not chunk:
                                break
                            out.write(chunk)
                    if not self._is_valid_file(tmp_path, spec):
                        raise ProviderError(
                            f"Downloaded {spec.filename} failed "
                            "verification (size or SHA-256 mismatch); "
                            "discarded."
                        )
                    os.replace(tmp_path, destination)
                except ProviderError:
                    tmp_path.unlink(missing_ok=True)
                    raise
                except Exception as exc:
                    tmp_path.unlink(missing_ok=True)
                    raise ProviderError(
                        f"Failed to download {spec.filename}: {exc}"
                    ) from exc
            # Force reload on next use in case files were replaced.
            self._vision_session = None
            self._text_session = None
            self._tokenizer = None
            self._load_error = None
        return self.health()

    # -- inference ---------------------------------------------------------
    def embed_image(self, pil_image: Image.Image) -> np.ndarray:
        """Normalized 512-d float32 embedding of an image (or crop)."""
        self.load()
        tensor = preprocess_image(pil_image)
        outputs = self._vision_session.run(None, {"pixel_values": tensor})
        return _normalize(outputs[0])

    def embed_text(self, text: str) -> np.ndarray:
        """Normalized 512-d float32 embedding of a text query."""
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Cannot embed empty text")
        self.load()
        assert self._tokenizer is not None  # set by load()
        ids = np.array([self._tokenizer.encode(text)], dtype=np.int64)
        outputs = self._text_session.run(None, {"input_ids": ids})
        return _normalize(outputs[0])

    def embed_texts(self, texts: Sequence[str]) -> np.ndarray:
        """Batch variant of :meth:`embed_text` -> ``(n, 512)`` float32.

        Rows are L2-normalized. Queries are padded with the EOT id to
        the longest sequence in the batch. Quantized-graph numerics
        make batch rows differ negligibly from :meth:`embed_text`
        (cosine > 0.999 measured); use one path consistently if exact
        reproducibility matters.
        """
        if not texts:
            return np.empty((0, EMBEDDING_DIM), dtype=np.float32)
        for text in texts:
            if not isinstance(text, str) or not text.strip():
                raise ValueError("Cannot embed empty text")
        self.load()
        assert self._tokenizer is not None
        rows = [self._tokenizer.encode(t) for t in texts]
        width = max(len(r) for r in rows)
        ids = np.full((len(rows), width), _EOT_ID, dtype=np.int64)
        for i, row in enumerate(rows):
            ids[i, : len(row)] = row
        outputs = self._text_session.run(None, {"input_ids": ids})
        batch = np.asarray(outputs[0], dtype=np.float32)
        if batch.ndim != 2 or batch.shape != (len(rows), EMBEDDING_DIM):
            raise ProviderError(
                f"Unexpected text embedding shape {batch.shape}"
            )
        return np.stack([_normalize(row) for row in batch])
