"""Deterministic synthetic mountain terrain for developing without real data.

Roughly mimics the Sälen setting: a north-south river valley around 350 m with
rounded fells rising to ~900 m on both sides. It is NOT the real landscape.
"""

from __future__ import annotations

import numpy as np

from ..config import WorldConfig


def _hash2(ix: np.ndarray, iy: np.ndarray, seed: int) -> np.ndarray:
    h = (ix * 374761393 + iy * 668265263 + seed * 2147483647) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((h ^ (h >> 16)) & 0xFFFF) / 65535.0


def value_noise(x: np.ndarray, y: np.ndarray, seed: int) -> np.ndarray:
    """Smooth value noise in [0, 1] with lattice spacing 1."""
    x0 = np.floor(x).astype(np.int64)
    y0 = np.floor(y).astype(np.int64)
    fx, fy = x - x0, y - y0
    sx, sy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    a, b = _hash2(x0, y0, seed), _hash2(x0 + 1, y0, seed)
    c, d = _hash2(x0, y0 + 1, seed), _hash2(x0 + 1, y0 + 1, seed)
    return (a + (b - a) * sx) + ((c + (d - c) * sx) - (a + (b - a) * sx)) * sy


def fbm(x: np.ndarray, y: np.ndarray, octaves: int, seed: int) -> np.ndarray:
    total = np.zeros_like(x)
    amp, freq, norm = 1.0, 1.0, 0.0
    for o in range(octaves):
        total += amp * value_noise(x * freq, y * freq, seed + o)
        norm += amp
        amp *= 0.5
        freq *= 2.0
    return total / norm


def make_source(cfg: WorldConfig, seed: int = 7):
    ce, _ = cfg.bbox.centre

    def source(e: np.ndarray, n: np.ndarray) -> np.ndarray:
        # Valley axis meanders around the box centre line.
        axis = ce + 2500 * np.sin(n / 6000.0)
        dist = np.abs(e - axis)
        valley = 350.0 + 480.0 * np.clip(dist / 7000.0, 0, 1) ** 1.3
        hills = (fbm(e / 2500.0, n / 2500.0, 6, seed) - 0.5) * 420.0
        detail = (fbm(e / 120.0, n / 120.0, 4, seed + 50) - 0.5) * 6.0
        return valley + hills * np.clip(dist / 3000.0, 0.2, 1.0) + detail

    return source
