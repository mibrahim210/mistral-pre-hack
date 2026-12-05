"""Process-independent seeding helpers (never use Python's ``hash()``)."""

from __future__ import annotations

import math
import zlib

import numpy as np


def key(text: str) -> int:
    """Stable 32-bit key for a string id."""
    return zlib.crc32(text.encode("utf-8"))


def second(ts: float) -> int:
    """Whole simulated second containing ``ts`` (non-negative, for seeding)."""
    return max(0, math.floor(ts + 1e-9))


def rng(*parts: int) -> np.random.Generator:
    """Generator seeded from a tuple of ints; negative ints are folded to unsigned 64-bit."""
    return np.random.default_rng([p & 0xFFFFFFFFFFFFFFFF for p in parts])
