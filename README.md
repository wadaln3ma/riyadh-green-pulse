# Riyadh Green Pulse

**How Riyadh's green cover and summer surface heat have changed since 2017, measured from space.**

<p>
  <a href="https://wadaln3ma.github.io/riyadh-green-pulse/"><b>Read the story</b></a> ·
  <a href="https://github.com/wadaln3ma/riyadh-green-pulse/actions/workflows/pipeline.yml"><img src="https://github.com/wadaln3ma/riyadh-green-pulse/actions/workflows/pipeline.yml/badge.svg" alt="pipeline"></a>
</p>

A before-and-after swipe map of vegetation and surface temperature for every summer since 2017,
the share of the city that is green each year, how much cooler green ground is than bare ground,
and the districts that greened or warmed most.

## How it works

```
Microsoft Planetary Computer (STAC)
   ├─ Sentinel-2 L2A: red, near-infrared, scene classification
   └─ Landsat 8/9 Collection 2 L2: surface temperature, QA
          │  pipeline/ (Python, runs in GitHub Actions)
          │   search → clearest summer days → load on one 30 m grid → mask clouds
          │   → per-pixel summer median → statistics, district cells, map layers
          ▼
web/public/data/   meta.json + WebP layers per year
          │  web/ (TypeScript, MapLibre GL)
          ▼
GitHub Pages
```

The whole chain runs for free: the imagery is public, the processing runs in GitHub Actions, and
the site is static. Every September a scheduled run adds the summer just ended.

### Method

- **Season:** June to August. In Riyadh's summer, rain-fed plants are dead, so anything green is irrigated:
  parks, street trees, gardens and farms.
- **Vegetation:** Sentinel-2 NDVI from the 12 clearest summer days, masked with the scene
  classification layer (only vegetation, bare soil, water and unclassified pixels are kept), median per pixel.
  Green cover is the share of the city with NDVI above 0.2.
- **The 2022 offset:** Sentinel-2 products from processing baseline 04.00 (January 2022) add 1000 to every
  reflectance. Left in, it would make NDVI drop sharply in 2022 for no real reason. The pipeline reads each
  scene's baseline and removes it; a test checks that NDVI is identical either side of the change.
- **Surface heat:** Landsat 8 and 9 surface temperature, masked with the QA band (fill, cloud, dilated
  cloud, cirrus and shadow), median per pixel. This is ground temperature at about 10:30, not air temperature.
- **Fair comparisons:** every statistic uses only pixels seen clearly in every year, so a cloudy summer
  can't look like a loss of green.
- **Grid:** Web Mercator at 33 m (about 30 m on the ground here), so the layers sit exactly on the web map.
- **Districts:** blocks of about 1.8 km, named after the nearest OpenStreetMap neighbourhood.

### Limits

A 30 m pixel mixes trees, roads and roofs, so new street trees show as a modest rise. Construction, new
paving, dust and irrigation schedules also move the numbers. District rankings show where to look, not verdicts.

## Run it

```bash
cd pipeline
pip install -r requirements.txt
python -m pytest -q tests                               # unit tests: offsets, masks, scaling, statistics
python -m pulse.run --out ../web/public/data            # real data, about 20–40 minutes
python -m pulse.run --out ../web/public/data --demo     # synthetic data, for front-end work

cd ../web
npm install && npm run dev
```

## Built with

Python, NumPy, pystac-client, odc-stac, rasterio, pyproj, Pillow; TypeScript, Vite, MapLibre GL JS;
GitHub Actions and GitHub Pages.

Data: Copernicus Sentinel-2 (ESA) and Landsat 8–9 (USGS/NASA) via Microsoft Planetary Computer.
Neighbourhood names © OpenStreetMap contributors. Base map © OpenFreeMap, OpenMapTiles, OpenStreetMap.

## Licence

MIT
