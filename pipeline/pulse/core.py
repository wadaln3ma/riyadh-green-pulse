"""Pure array maths for the pipeline: no network, fully unit-tested."""
from __future__ import annotations

import math
import warnings

import numpy as np

# Sentinel-2 scene classification (SCL) classes that are safe to use:
# 4 vegetation, 5 bare soil, 6 water, 7 unclassified. Everything else is cloud,
# shadow, cirrus, snow, saturated or missing.
S2_CLEAR_CLASSES = (4, 5, 6, 7)

# Landsat Collection 2 Level-2 surface temperature (ST_B10) scaling, in kelvin.
ST_SCALE = 0.00341802
ST_OFFSET = 149.0

# Summer NDVI above this counts as "green": in Riyadh's summer only irrigated plants reach it.
GREEN_NDVI = 0.2
BARE_NDVI = 0.1


def baseline_offset(processing_baseline: str | None) -> int:
    """Sentinel-2 products from processing baseline 04.00 (January 2022) add 1000 to every
    reflectance value. Without removing it, NDVI after 2022 would be biased."""
    try:
        return 1000 if float(processing_baseline or 0) >= 4.0 else 0
    except ValueError:
        return 0


def s2_reflectance(dn: np.ndarray, offset: int) -> np.ndarray:
    r = (dn.astype("float32") - offset) / 10000.0
    r[dn == 0] = np.nan  # 0 is "no data"
    return r


def ndvi(red: np.ndarray, nir: np.ndarray) -> np.ndarray:
    with np.errstate(divide="ignore", invalid="ignore"):
        s = nir + red
        v = (nir - red) / s
    v[~np.isfinite(v) | (s <= 0)] = np.nan
    return np.clip(v, -1, 1)


def s2_clear(scl: np.ndarray) -> np.ndarray:
    return np.isin(scl, S2_CLEAR_CLASSES)


def landsat_celsius(dn: np.ndarray) -> np.ndarray:
    t = dn.astype("float32") * ST_SCALE + ST_OFFSET - 273.15
    t[dn == 0] = np.nan
    return t


def landsat_clear(qa: np.ndarray) -> np.ndarray:
    """QA_PIXEL bits 0–4: fill, dilated cloud, cirrus, cloud, cloud shadow. All must be 0."""
    return (qa.astype("uint32") & 0b11111) == 0


def robust_median(stack: np.ndarray, min_obs: int = 3) -> np.ndarray:
    """Per-pixel median over time, NaN where fewer than min_obs clear observations."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=RuntimeWarning)
        med = np.nanmedian(stack, axis=0)
    med[np.sum(np.isfinite(stack), axis=0) < min_obs] = np.nan
    return med.astype("float32")


def colorize(a: np.ndarray, stops: list[tuple[float, tuple[int, int, int, int]]], vmin: float, vmax: float) -> np.ndarray:
    """Map values to RGBA through colour stops at positions 0..1. NaN becomes transparent."""
    t = np.clip((a - vmin) / (vmax - vmin), 0, 1)
    pos = np.array([s[0] for s in stops])
    out = np.zeros(a.shape + (4,), dtype="uint8")
    for c in range(4):
        out[..., c] = np.interp(np.nan_to_num(t), pos, [s[1][c] for s in stops]).round().astype("uint8")
    out[~np.isfinite(a)] = 0
    return out


def block_means(a: np.ndarray, cell: int, min_valid: float = 0.5) -> np.ndarray:
    """Mean of each cell×cell block; NaN where under min_valid of the block has data.
    Partial blocks at the right and bottom edges are dropped."""
    h, w = (a.shape[0] // cell) * cell, (a.shape[1] // cell) * cell
    b = a[:h, :w].reshape(h // cell, cell, w // cell, cell)
    valid = np.isfinite(b).sum(axis=(1, 3))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=RuntimeWarning)
        m = np.nanmean(b, axis=(1, 3))
    m[valid < min_valid * cell * cell] = np.nan
    return m.astype("float32")


def share_above(a: np.ndarray, threshold: float, mask: np.ndarray | None = None) -> float:
    v = a[mask] if mask is not None else a[np.isfinite(a)]
    v = v[np.isfinite(v)]
    return float((v > threshold).mean()) if v.size else float("nan")


def mean_where(a: np.ndarray, mask: np.ndarray) -> float:
    v = a[mask & np.isfinite(a)]
    return float(v.mean()) if v.size else float("nan")


def trend_per_year(years: list[int], values: list[float]) -> float:
    """Least-squares slope, ignoring missing years. NaN with fewer than 3 points."""
    pts = [(y, v) for y, v in zip(years, values) if v is not None and math.isfinite(v)]
    if len(pts) < 3:
        return float("nan")
    x, y = np.array(pts, dtype=float).T
    return float(np.polyfit(x, y, 1)[0])


def haversine_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    r = math.radians
    h = math.sin(r(lat2 - lat1) / 2) ** 2 + math.cos(r(lat1)) * math.cos(r(lat2)) * math.sin(r(lon2 - lon1) / 2) ** 2
    return 2 * 6371008.8 * math.asin(min(1.0, math.sqrt(h)))
