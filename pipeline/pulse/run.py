"""Build the map layers and statistics for the website.

    python -m pulse.run --out ../web/public/data             # real data (needs internet)
    python -m pulse.run --out ../web/public/data --demo      # synthetic data for front-end work
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import math
from pathlib import Path

import numpy as np
import requests
from PIL import Image
from pyproj import Transformer

from . import core

log = logging.getLogger("pulse")

BBOX = (46.50, 24.55, 46.90, 24.95)  # central Riyadh, lon/lat
CELL_PX = 60                          # ≈ 1.8 km district cells at 33 Mercator metres a pixel

# Colour ramps. Values below "faint" fade out so the base map shows through the desert.
NDVI_STOPS = [(0.0, (0, 0, 0, 0)), (0.12, (183, 196, 120, 0)), (0.2, (130, 170, 70, 170)), (0.35, (46, 125, 50, 225)), (0.6, (10, 72, 28, 245)), (1.0, (5, 50, 20, 255))]
LST_STOPS = [(0.0, (255, 241, 168, 200)), (0.3, (254, 178, 76, 210)), (0.55, (240, 59, 32, 220)), (0.8, (165, 15, 60, 230)), (1.0, (73, 0, 60, 240))]
DIFF_NDVI = [(0.0, (140, 81, 10, 230)), (0.4, (216, 179, 101, 120)), (0.5, (245, 245, 245, 0)), (0.6, (90, 180, 172, 150)), (1.0, (1, 102, 94, 240))]
DIFF_LST = [(0.0, (33, 102, 172, 230)), (0.4, (146, 197, 222, 120)), (0.5, (247, 247, 247, 0)), (0.6, (244, 165, 130, 140)), (1.0, (178, 24, 43, 240))]
RANGES = {"ndvi": (0.0, 0.6), "lst": (35.0, 60.0), "ndvi_change": (-0.2, 0.2), "lst_change": (-5.0, 5.0)}


def save_layer(path: Path, rgba: np.ndarray):
    """WebP keeps transparency at a fraction of PNG's size; every current browser shows it."""
    Image.fromarray(rgba, "RGBA").save(path.with_suffix(".webp"), "WEBP", quality=80, method=4)


def corners(bounds, crs: str):
    """Image corners as lon/lat, in MapLibre's order: top-left, top-right, bottom-right, bottom-left."""
    to = Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
    l, b, r, t = bounds
    return [[round(c, 6) for c in to.transform(x, y)] for x, y in [(l, t), (r, t), (r, b), (l, b)]]


def place_names(bbox) -> list[tuple[str, str | None, float, float]]:
    """Neighbourhood names from OpenStreetMap: (English name, Arabic name, lon, lat)."""
    q = f'[out:json][timeout:60];node["place"~"suburb|neighbourhood|quarter"]({bbox[1]},{bbox[0]},{bbox[3]},{bbox[2]});out;'
    for url in ("https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"):
        try:
            r = requests.post(url, data={"data": q}, timeout=90, headers={"User-Agent": "riyadh-green-pulse (github.com/wadaln3ma)"})
            r.raise_for_status()
            out = []
            for e in r.json()["elements"]:
                tags = e.get("tags", {})
                en = tags.get("name:en") or tags.get("name")
                if en:
                    out.append((en, tags.get("name:ar") or tags.get("name"), e["lon"], e["lat"]))
            log.info("Found %d place names", len(out))
            return out
        except Exception as ex:  # noqa: BLE001 - names are a nicety, never fatal
            log.warning("Overpass %s failed: %s", url, ex)
    return []


def nearest_name(lon, lat, places, max_m=2500):
    best = min(places, key=lambda p: core.haversine_m(lon, lat, p[2], p[3]), default=None)
    return (best[0], best[1]) if best and core.haversine_m(lon, lat, best[2], best[3]) <= max_m else (None, None)


def synthetic(years, shape=(1400, 1350), seed=7):
    """Plausible fake layers for building the website offline. Marked demo: true in meta.json."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:shape[0], 0:shape[1]] / np.array(shape).reshape(2, 1, 1)
    base = 0.06 + 0.02 * rng.random(shape)
    parks = [(rng.random(), rng.random(), rng.uniform(0.01, 0.04)) for _ in range(40)]
    ndvi, lst = {}, {}
    for k, y in enumerate(years):
        v = base.copy()
        for i, (py, px, r) in enumerate(parks):
            grow = 1 + (0.6 * k / max(1, len(years) - 1) if i % 3 == 0 else 0)
            v += 0.35 * np.exp(-(((yy - py) ** 2 + (xx - px) ** 2) / (r * grow) ** 2))
        v = np.clip(v + 0.015 * rng.standard_normal(shape), -0.1, 0.9).astype("float32")
        ndvi[y] = v
        lst[y] = (50 + 0.12 * k - 14 * (v - 0.08) + 1.5 * rng.standard_normal(shape)).astype("float32")
    return ndvi, lst


def build(years: list[int], out: Path, demo: bool, cache: Path | None = None):
    out.mkdir(parents=True, exist_ok=True)
    ndvi, lst, counts = {}, {}, {}
    if demo:
        ndvi, lst = synthetic(years)
        merc = Transformer.from_crs("EPSG:4326", "EPSG:3857", always_xy=True)
        (l, b), (r, t) = merc.transform(BBOX[0], BBOX[1]), merc.transform(BBOX[2], BBOX[3])
        bounds, crs = (l, b, r, t), "EPSG:3857"
        counts = {y: (12, 10) for y in years}
        places = [("Al Olaya", "العليا", 46.680, 24.700), ("Al Malqa", "الملقا", 46.610, 24.810), ("Al Wizarat", "الوزارات", 46.725, 24.665)]
    else:
        from .fetch import Grid, catalog, landsat_lst, sentinel2_ndvi
        grid, cat = Grid(BBOX), catalog()
        for y in years:
            f = cache / f"{y}.npz" if cache else None
            if f and f.exists():  # a year already processed by an earlier run
                z = np.load(f)
                ndvi[y], lst[y], counts[y] = z["ndvi"], z["lst"], tuple(int(v) for v in z["counts"])
                bounds, crs = tuple(float(v) for v in z["bounds"]), str(z["crs"])
                log.info("Year %s from cache", y)
                continue
            ndvi[y], geobox, n_days = sentinel2_ndvi(cat, grid, y)
            lst[y], n_scenes = landsat_lst(cat, grid, y)
            counts[y] = (n_days, n_scenes)
            bounds, crs = tuple(geobox.boundingbox), str(geobox.crs)
            if f:
                f.parent.mkdir(parents=True, exist_ok=True)
                np.savez_compressed(f, ndvi=ndvi[y], lst=lst[y], counts=np.array(counts[y]), bounds=np.array(bounds), crs=np.array(crs))
        places = place_names(BBOX)

    # Compare like with like: only pixels seen clearly in every year.
    common = np.logical_and.reduce([np.isfinite(ndvi[y]) & np.isfinite(lst[y]) for y in years])
    log.info("Pixels valid in every year: %.1f%%", 100 * common.mean())

    city = []
    for y in years:
        green, bare = common & (ndvi[y] > core.GREEN_NDVI), common & (ndvi[y] < core.BARE_NDVI)
        city.append({
            "year": y,
            "ndviMean": round(core.mean_where(ndvi[y], common), 4),
            "greenCover": round(core.share_above(ndvi[y], core.GREEN_NDVI, common), 5),
            "lstMean": round(core.mean_where(lst[y], common), 2),
            "lstGreen": round(core.mean_where(lst[y], green), 2),
            "lstBare": round(core.mean_where(lst[y], bare), 2),
            "sentinelDays": counts[y][0], "landsatScenes": counts[y][1],
        })
        save_layer(out / f"ndvi_{y}.webp", core.colorize(np.where(common, ndvi[y], np.nan), NDVI_STOPS, *RANGES["ndvi"]))
        save_layer(out / f"lst_{y}.webp", core.colorize(np.where(common, lst[y], np.nan), LST_STOPS, *RANGES["lst"]))

    first, last = years[0], years[-1]
    save_layer(out / "ndvi_change.webp", core.colorize(np.where(common, ndvi[last] - ndvi[first], np.nan), DIFF_NDVI, *RANGES["ndvi_change"]))
    save_layer(out / "lst_change.webp", core.colorize(np.where(common, lst[last] - lst[first], np.nan), DIFF_LST, *RANGES["lst_change"]))

    # District cells: block means on the common mask, located by their centre.
    h, w = ndvi[first].shape
    to_ll = Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
    px = (bounds[2] - bounds[0]) / w, (bounds[3] - bounds[1]) / h
    cn = {y: core.block_means(np.where(common, ndvi[y], np.nan), CELL_PX) for y in years}
    cl = {y: core.block_means(np.where(common, lst[y], np.nan), CELL_PX) for y in years}
    cells = []
    for i in range(cn[first].shape[0]):
        for j in range(cn[first].shape[1]):
            nv, lv = [cn[y][i, j] for y in years], [cl[y][i, j] for y in years]
            if not all(map(math.isfinite, nv + lv)):
                continue
            lon, lat = to_ll.transform(bounds[0] + (j + 0.5) * CELL_PX * px[0], bounds[3] - (i + 0.5) * CELL_PX * px[1])
            en, ar = nearest_name(lon, lat, places)
            cells.append({"id": f"{i}-{j}", "lon": round(lon, 5), "lat": round(lat, 5), "name": en, "nameAr": ar,
                          "ndvi": [round(float(v), 4) for v in nv], "lst": [round(float(v), 2) for v in lv]})

    meta = {
        "demo": demo,
        "generated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d"),
        "bbox": BBOX, "corners": corners(bounds, crs), "years": years,
        "season": "June to August", "greenThreshold": core.GREEN_NDVI, "bareThreshold": core.BARE_NDVI,
        "ranges": RANGES, "commonShare": round(float(common.mean()), 4), "cellKm": round(CELL_PX * px[0] / 1000 * math.cos(math.radians(24.75)), 2),
        "city": city,
        "trend": {
            "greenCoverPerYear": core.trend_per_year(years, [c["greenCover"] for c in city]),
            "lstPerYear": core.trend_per_year(years, [c["lstMean"] for c in city]),
        },
        "cells": cells,
    }
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
    log.info("Wrote %d years, %d cells to %s", len(years), len(cells), out)
    return meta


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--years", default=f"2017-{dt.date.today().year - (dt.date.today().month < 9)}")
    p.add_argument("--demo", action="store_true")
    p.add_argument("--cache", type=Path, help="keep each processed year here, so reruns skip it")
    a = p.parse_args()
    lo, _, hi = a.years.partition("-")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    build(list(range(int(lo), int(hi or lo) + 1)), a.out, a.demo, a.cache)


if __name__ == "__main__":
    main()
