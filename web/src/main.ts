import { ImageSource, Map as MapLibre, NavigationControl, Popup, setWorkerUrl, type StyleSpecification } from 'maplibre-gl';
import 'maplibre-gl/dist/maplibre-gl.css';
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url';
import './style.css';

setWorkerUrl(workerUrl);

interface City { year: number; ndviMean: number; greenCover: number; lstMean: number; lstGreen: number; lstBare: number; sentinelDays: number; landsatScenes: number }
interface Cell { id: string; lon: number; lat: number; name: string | null; nameAr: string | null; ndvi: number[]; lst: number[] }
interface Meta {
  demo: boolean; generated: string; years: number[]; corners: [number, number][]; season: string;
  greenThreshold: number; cellKm: number; city: City[]; trend: { greenCoverPerYear: number; lstPerYear: number }; cells: Cell[];
}
type Layer = 'ndvi' | 'lst' | 'change';

const $ = <T extends HTMLElement = HTMLElement>(s: string) => document.querySelector(s) as T;
const esc = (s: string) => s.replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]!);
const pct = (x: number, dp = 1) => `${(x * 100).toFixed(dp)}%`;
const signed = (x: number, dp = 1, unit = '') => `${x > 0 ? '+' : x < 0 ? '−' : ''}${Math.abs(x).toFixed(dp)}${unit}`;
const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
const params = new URLSearchParams(location.search);
const BLANK: StyleSpecification = { version: 8, sources: {}, layers: [{ id: 'bg', type: 'background', paint: { 'background-color': '#ece9e2' } }] };
const STYLE = params.get('style') === 'blank' ? BLANK : 'https://tiles.openfreemap.org/styles/positron';
const LEGENDS: Record<string, [string, string, string]> = {
  ndvi: ['linear-gradient(90deg,#b7c47800 0%,#b7c47800 20%,#82aa46 33%,#2e7d32 58%,#0a481c 100%)', 'Bare (NDVI 0)', 'Dense green (0.6+)'],
  lst: ['linear-gradient(90deg,#fff1a8,#feb24c 30%,#f03b20 55%,#a50f3c 80%,#49003c)', '35 °C', '60 °C'],
  ndvi_change: ['linear-gradient(90deg,#8c510a,#d8b365 40%,#f5f5f500 50%,#5ab4ac 60%,#01665e)', 'Lost green (−0.2)', 'Gained green (+0.2)'],
  lst_change: ['linear-gradient(90deg,#2166ac,#92c5de 40%,#f7f7f700 50%,#f4a582 60%,#b2182b)', 'Cooled 5 °C', 'Warmed 5 °C'],
};

async function main() {
  const meta: Meta = await (await fetch('data/meta.json')).json();
  $('#demo').hidden = !meta.demo;
  const Y = meta.years, first = meta.city[0], last = meta.city[meta.city.length - 1];
  const y0 = Y[0], y1 = Y[Y.length - 1];

  /* ---------- the story in numbers ---------- */
  const gcChange = last.greenCover - first.greenCover;
  const gapLast = last.lstBare - last.lstGreen;
  const gapAll = meta.city.reduce((s, c) => s + (c.lstBare - c.lstGreen), 0) / meta.city.length;
  const growth = first.greenCover > 0 ? last.greenCover / first.greenCover - 1 : 0;
  const coolerEvery = meta.city.every(c => c.lstGreen < c.lstBare);
  const lstLo = Math.min(...meta.city.map(c => c.lstMean)), lstHi = Math.max(...meta.city.map(c => c.lstMean));
  $('#headline').textContent = Math.abs(gcChange) < 0.001
    ? `Riyadh's green cover has held steady since ${y0}`
    : `Riyadh's green cover ${gcChange > 0 ? 'grew' : 'shrank'} from ${pct(first.greenCover)} to ${pct(last.greenCover)} of the city since ${y0}`;
  $('#dek').textContent = `Measured from space each summer (${meta.season}) with Sentinel-2 and Landsat imagery. In summer ${y1}, green ground was ${gapLast.toFixed(1)} °C cooler than bare ground.`;
  $('#figs').innerHTML = [
    ['Green cover', `${pct(last.greenCover)}<small>${signed(gcChange * 100, 1)} points since ${y0}</small>`],
    ['Green ground vs bare', `${gapLast.toFixed(1)} °C cooler<small>summer ${y1} surface temperature</small>`],
    ['Green ground', `${signed(growth * 100, 0, '%')}<small>more of it than in ${y0}</small>`],
  ].map(([k, v]) => `<div><dt>${k}</dt><dd class="mono">${v}</dd></div>`).join('');

  $('#h-green').textContent = gcChange >= 0 ? `Green cover rose in ${Y.length} summers` : `Green cover fell over ${Y.length} summers`;
  $('#p-green').innerHTML = `Share of the city with summer NDVI above ${meta.greenThreshold}: <b>${pct(first.greenCover)}</b> in ${y0}, <b>${pct(last.greenCover)}</b> in ${y1}. The trend is <b>${signed(meta.trend.greenCoverPerYear * 100, 2)} points a year</b>.`;
  const maxGc = Math.max(...meta.city.map(c => c.greenCover));
  $('#bars').innerHTML = meta.city.map((c, i) => `<div class="bar${i === meta.city.length - 1 ? ' last' : ''}"><span>${c.year}</span><i style="width:${(c.greenCover / maxGc) * 100}%"></i><b>${pct(c.greenCover)}</b></div>`).join('');

  $('#h-heat').textContent = coolerEvery ? `Green ground was cooler in every one of ${Y.length} summers` : 'Green ground usually runs cooler';
  $('#p-heat').innerHTML = `Irrigated green ground averaged <b>${gapAll.toFixed(1)} °C cooler</b> than bare ground when Landsat passes in the late morning. The city as a whole swings with each year's weather, from ${lstLo.toFixed(1)} to ${lstHi.toFixed(1)} °C on average, so the steady signal is the gap, not the yearly average.`;
  drawHeat(meta.city);

  $('#thr').textContent = String(meta.greenThreshold);
  $('#cellkm').textContent = meta.cellKm.toFixed(1);
  $('#gen').textContent = `Updated ${meta.generated}.`;

  /* ---------- districts ---------- */
  const label = (c: Cell) => c.name ?? `Area at ${c.lat.toFixed(3)}°N, ${c.lon.toFixed(3)}°E`;
  const dN = (c: Cell) => c.ndvi[c.ndvi.length - 1] - c.ndvi[0];
  const dT = (c: Cell) => c.lst[c.lst.length - 1] - c.lst[0];
  const greenest = [...meta.cells].sort((a, b) => dN(b) - dN(a)).slice(0, 8);
  const hottest = [...meta.cells].sort((a, b) => dT(b) - dT(a)).slice(0, 8);
  $('#p-cells').textContent = `The city split into ${meta.cells.length} cells of about ${meta.cellKm.toFixed(1)} km. Pick one to see it on the map.`;
  const row = (c: Cell, v: string, cls: string) => `<li><button data-cell="${c.id}"><span>${esc(label(c))}${c.nameAr && c.nameAr !== c.name ? `<small lang="ar">${esc(c.nameAr)}</small>` : ''}</span><span class="${cls}">${v}</span></button></li>`;
  $('#rank-green').innerHTML = greenest.map(c => row(c, `NDVI ${signed(dN(c), 3)}`, 'up')).join('');
  $('#rank-heat').innerHTML = hottest.map(c => row(c, signed(dT(c), 1, ' °C'), 'hot')).join('');

  /* ---------- maps ---------- */
  for (const y of Y) for (const sel of ['#yl', '#yr']) $(sel).insertAdjacentHTML('beforeend', `<option value="${y}">${y}</option>`);
  const state = { layer: 'ndvi' as Layer, yl: y0, yr: y1, split: 50 };
  $<HTMLSelectElement>('#yl').value = String(y0);
  $<HTMLSelectElement>('#yr').value = String(y1);

  const gl = (() => { try { const c = document.createElement('canvas'); return !!(c.getContext('webgl2') || c.getContext('webgl')); } catch { return false; } })();
  const maps: MapLibre[] = [];
  if (!gl) $('#maps').insertAdjacentHTML('beforeend', '<p class="nomap">This browser can\'t draw maps because WebGL is turned off. The figures below still tell the story.</p>');
  else for (const id of ['mapL', 'mapR']) {
    const c = meta.corners, lons = c.map(p => p[0]), lats = c.map(p => p[1]);
    const m = new MapLibre({
      container: id, style: STYLE, attributionControl: { compact: true }, cooperativeGestures: matchMedia('(pointer: coarse)').matches,
      bounds: [[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]], fitBoundsOptions: { padding: 10 },
    });
    maps.push(m);
  }
  const [mapL, mapR] = maps;
  if (mapR) mapR.addControl(new NavigationControl({ showCompass: false }), 'bottom-right');

  // Keep the two maps on the same view.
  let syncing = false;
  for (const [a, b] of [[mapL, mapR], [mapR, mapL]] as const) {
    a?.on('move', () => { if (syncing || !b) return; syncing = true; b.jumpTo({ center: a.getCenter(), zoom: a.getZoom(), bearing: a.getBearing(), pitch: a.getPitch() }); syncing = false; });
  }

  const urls = (): [string, string, string, string] => state.layer === 'change'
    ? ['data/ndvi_change.webp', 'data/lst_change.webp', `Vegetation change ${y0}–${y1}`, `Heat change ${y0}–${y1}`]
    : [`data/${state.layer}_${state.yl}.webp`, `data/${state.layer}_${state.yr}.webp`, String(state.yl), String(state.yr)];

  function setOverlay(m: MapLibre | undefined, url: string) {
    if (!m || !m.isStyleLoaded()) return;
    const src = m.getSource('overlay') as ImageSource | undefined;
    if (src) src.updateImage({ url, coordinates: meta.corners as [[number, number], [number, number], [number, number], [number, number]] });
  }
  function render() {
    const [l, r, tl, tr] = urls();
    setOverlay(mapL, l); setOverlay(mapR, r);
    $('#tagL').textContent = tl; $('#tagR').textContent = tr;
    $('#years').hidden = state.layer === 'change';
    document.querySelectorAll<HTMLButtonElement>('[data-layer]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.layer === state.layer)));
    const leg = state.layer === 'change' ? [LEGENDS.ndvi_change, LEGENDS.lst_change] : [LEGENDS[state.layer]];
    $('#legend').innerHTML = leg.map(([g, a, b]) => `<span>${a}</span><i class="ramp" style="background:${g}"></i><span>${b}</span>`).join('<span aria-hidden="true">·</span>');
  }

  maps.forEach((m, i) => {
    let ready = false;
    const fallback = window.setTimeout(() => { if (!ready) m.setStyle(BLANK); }, 8000);
    m.on('style.load', () => {
      ready = true; clearTimeout(fallback);
      const [l, r] = urls();
      m.addSource('overlay', { type: 'image', url: i ? r : l, coordinates: meta.corners as [[number, number], [number, number], [number, number], [number, number]] });
      // Under the labels when the base map has them, so street names stay readable.
      const firstSymbol = m.getStyle().layers.find(x => x.type === 'symbol')?.id;
      m.addLayer({ id: 'overlay', type: 'raster', source: 'overlay', paint: { 'raster-opacity': 0.9, 'raster-fade-duration': 0 } }, firstSymbol);
    });
    m.on('click', e => showCell(e.lngLat.lng, e.lngLat.lat));
  });

  document.querySelectorAll<HTMLButtonElement>('[data-layer]').forEach(b => b.addEventListener('click', () => { state.layer = b.dataset.layer as Layer; render(); }));
  $<HTMLSelectElement>('#yl').addEventListener('change', e => { state.yl = Number((e.target as HTMLSelectElement).value); render(); });
  $<HTMLSelectElement>('#yr').addEventListener('change', e => { state.yr = Number((e.target as HTMLSelectElement).value); render(); });

  /* swipe handle */
  const handle = $('#handle'), box = $('#maps');
  const setSplit = (p: number) => {
    state.split = Math.min(100, Math.max(0, p));
    handle.style.left = `${state.split}%`;
    $('#mapR').style.clipPath = `inset(0 0 0 ${state.split}%)`;
    handle.setAttribute('aria-valuenow', String(Math.round(state.split)));
  };
  let dragging = false;
  handle.addEventListener('pointerdown', e => { dragging = true; handle.setPointerCapture(e.pointerId); });
  handle.addEventListener('pointermove', e => { if (dragging) { const r = box.getBoundingClientRect(); setSplit(((e.clientX - r.left) / r.width) * 100); } });
  handle.addEventListener('pointerup', () => (dragging = false));
  handle.addEventListener('keydown', e => {
    const d = { ArrowLeft: -5, ArrowRight: 5, Home: -100, End: 100 }[e.key];
    if (d !== undefined) { e.preventDefault(); setSplit(state.split + d); }
  });

  /* cell popups */
  let popup: Popup | null = null;
  function showCell(lon: number, lat: number, cell?: Cell) {
    const near = cell ?? meta.cells.reduce<{ c: Cell | null; d: number }>((best, c) => {
      const d = Math.hypot((c.lon - lon) * Math.cos((lat * Math.PI) / 180), c.lat - lat);
      return d < best.d ? { c, d } : best;
    }, { c: null, d: 0.012 }).c;
    if (!near || !mapR) return;
    popup?.remove();
    const yi = (y: number) => Y.indexOf(y);
    const [a, b] = state.layer === 'change' ? [y0, y1] : [state.yl, state.yr];
    const html = `<div class="popup"><b>${esc(label(near))}</b>${near.nameAr && near.nameAr !== near.name ? `<span lang="ar">${esc(near.nameAr)}</span><br>` : ''}
      NDVI ${near.ndvi[yi(a)].toFixed(3)} in ${a}, ${near.ndvi[yi(b)].toFixed(3)} in ${b}<br>
      Surface ${near.lst[yi(a)].toFixed(1)} °C in ${a}, ${near.lst[yi(b)].toFixed(1)} °C in ${b}</div>`;
    popup = new Popup({ closeButton: true, maxWidth: '280px' }).setLngLat([near.lon, near.lat]).setHTML(html).addTo(mapR);
  }
  document.querySelectorAll<HTMLButtonElement>('[data-cell]').forEach(b => b.addEventListener('click', () => {
    const c = meta.cells.find(x => x.id === b.dataset.cell)!;
    $('.mapband').scrollIntoView({ behavior: reduce ? 'auto' : 'smooth' });
    mapR?.flyTo({ center: [c.lon, c.lat], zoom: 13.2, duration: reduce ? 0 : 1600 });
    showCell(c.lon, c.lat, c);
  }));

  render();
}

function drawHeat(city: City[]) {
  const svg = document.getElementById('heat') as unknown as SVGSVGElement;
  const draw = () => {
    const W = svg.clientWidth || 600, H = 300, L = 44, R = 16, T = 14, B = 30;
    const vals = city.flatMap(c => [c.lstBare, c.lstGreen, c.lstMean]);
    const lo = Math.floor(Math.min(...vals) - 1), hi = Math.ceil(Math.max(...vals) + 1);
    const x = (i: number) => L + (i / Math.max(1, city.length - 1)) * (W - L - R);
    const y = (v: number) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
    const line = (k: keyof City, col: string, w: number) => `<polyline fill="none" stroke="${col}" stroke-width="${w}" stroke-linejoin="round" points="${city.map((c, i) => `${x(i)},${y(c[k] as number)}`).join(' ')}"/>`;
    const step = (hi - lo) > 12 ? 4 : 2, ticks: number[] = [];
    for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) ticks.push(v);
    svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    svg.innerHTML =
      ticks.map(v => `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="#e5e8e0"/><text x="${L - 8}" y="${y(v) + 4}" text-anchor="end">${v} °C</text>`).join('') +
      city.map((c, i) => (city.length <= 6 || i % 2 === 0 || i === city.length - 1) ? `<text x="${x(i)}" y="${H - 8}" text-anchor="middle">${c.year}</text>` : '').join('') +
      `<path d="M${city.map((c, i) => `${x(i)},${y(c.lstBare)}`).join('L')}L${[...city].reverse().map((c, i) => `${x(city.length - 1 - i)},${y(c.lstGreen)}`).join('L')}Z" fill="#d4442a14"/>` +
      line('lstMean', '#9aa39b', 2) + line('lstBare', '#d4442a', 3.5) + line('lstGreen', '#1f7a3f', 3.5);
  };
  const ro = new ResizeObserver(draw);
  ro.observe(svg);
}

main().catch(e => {
  document.body.insertAdjacentHTML('afterbegin', `<p style="padding:16px;background:#fde2e1">Could not load the data: ${esc(String(e))}</p>`);
});
