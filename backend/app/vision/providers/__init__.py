"""Detection provider implementations."""

from .fake import FakeProvider
from .yolox import VARIANTS, YoloxProvider

__all__ = ["FakeProvider", "VARIANTS", "YoloxProvider"]
