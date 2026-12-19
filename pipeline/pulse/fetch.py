"""Download summer composites from Microsoft Planetary Computer (free, no account)."""
from __future__ import annotations

import logging
import os
from collections import defaultdict
from dataclasses import dataclass

import numpy as np
import odc.stac
import planetary_computer
import pystac_client

from . import core

log = logging.getLogger("pulse")

# Cloud storage occasionally drops a request; retry before giving up on a file.
os.environ.setdefault("GDAL_HTTP_MAX_RETRY", "5")
os.environ.setdefault("GDAL_HTTP_RETRY_DELAY", "3")
STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"


@dataclass
class Grid:
    bbox: tuple[float, float, float, float]  # lon/lat
    crs: str = "EPSG:3857"                  # Web Mercator, so layers drop straight onto the web map
    resolution: float = 33.0                # Mercator metres ≈ 30 m on the ground at Riyadh's latitude


def catalog():
    return pystac_client.Client.open(STAC, modifier=planetary_computer.sign_inplace)


def best_days(items, max_days: int):
    """Keep the clearest acquisition days. A city can span several tiles per day."""
    by_day = defaultdict(list)
    for it in items:
        by_day[it.datetime.date()].append(it)
    ranked = sorted(by_day.items(), key=lambda kv: np.mean([i.properties.get("eo:cloud_cover", 100) for i in kv[1]]))
    keep = ranked[:max_days]
    return [i for _, day in keep for i in day], {d: day for d, day in keep}


def summer(year: int) -> str:
    # June to August: rain-fed plants are dead, so anything green is irrigated.
    return f"{year}-06-01/{year}-08-31"


def sentinel2_ndvi(cat, grid: Grid, year: int, max_days: int = 12):
    items = list(cat.search(collections=["sentinel-2-l2a"], bbox=grid.bbox, datetime=summer(year),
                            query={"eo:cloud_cover": {"lt": 20}}).items())
    if not items:
        raise RuntimeError(f"No Sentinel-2 scenes for summer {year}")
    items, days = best_days(items, max_days)
    offsets = {d: max(core.baseline_offset(i.properties.get("s2:processing_baseline")) for i in its) for d, its in days.items()}
    ds = odc.stac.load(items, bands=["B04", "B08", "SCL"], bbox=grid.bbox, crs=grid.crs, resolution=grid.resolution,
                       groupby="solar_day", resampling={"*": "average", "SCL": "nearest"},
                       fail_on_error=False).load()  # a file that still fails reads as no data, which the masks drop
    stack = []
    for t in range(ds.sizes["time"]):
        day = ds.time.values[t].astype("datetime64[D]").item()
        off = offsets.get(day, max(offsets.values()))
        v = core.ndvi(core.s2_reflectance(ds.B04.values[t], off), core.s2_reflectance(ds.B08.values[t], off))
        v[~core.s2_clear(ds.SCL.values[t])] = np.nan
        stack.append(v)
    log.info("Sentinel-2 %s: %d days, %d tiles, offsets %s", year, len(stack), len(items), sorted(set(offsets.values())))
    return core.robust_median(np.stack(stack)), ds.odc.geobox, len(stack)


def landsat_lst(cat, grid: Grid, year: int, max_scenes: int = 14):
    items = list(cat.search(collections=["landsat-c2-l2"], bbox=grid.bbox, datetime=summer(year),
                            query={"eo:cloud_cover": {"lt": 20}, "platform": {"in": ["landsat-8", "landsat-9"]}}).items())
    if not items:
        raise RuntimeError(f"No Landsat scenes for summer {year}")
    items, _ = best_days(items, max_scenes)
    ds = odc.stac.load(items, bands=["lwir11", "qa_pixel"], bbox=grid.bbox, crs=grid.crs, resolution=grid.resolution,
                       groupby="solar_day", resampling={"lwir11": "bilinear", "qa_pixel": "nearest"},
                       fail_on_error=False).load()
    stack = []
    for t in range(ds.sizes["time"]):
        c = core.landsat_celsius(ds.lwir11.values[t])
        c[~core.landsat_clear(ds.qa_pixel.values[t])] = np.nan
        stack.append(c)
    log.info("Landsat %s: %d scenes", year, len(stack))
    return core.robust_median(np.stack(stack)), len(stack)
