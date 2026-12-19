import json

from pulse.run import build


def test_demo_build_writes_every_layer_and_sane_stats(tmp_path):
    meta = build([2017, 2018, 2019], tmp_path, demo=True)
    for y in meta["years"]:
        assert (tmp_path / f"ndvi_{y}.webp").exists() and (tmp_path / f"lst_{y}.webp").exists()
    assert (tmp_path / "ndvi_change.webp").exists() and (tmp_path / "lst_change.webp").exists()
    m = json.loads((tmp_path / "meta.json").read_text())
    assert m["demo"] is True and len(m["corners"]) == 4
    c = m["city"][0]
    assert 0 < c["greenCover"] < 1 and c["lstGreen"] < c["lstBare"]
    assert m["cells"] and len(m["cells"][0]["ndvi"]) == 3
    # corners are lon/lat around the bounding box, top-left first
    (tl_lon, tl_lat), (_, _), (br_lon, br_lat), _ = m["corners"]
    assert abs(tl_lon - 46.50) < 1e-3 and abs(tl_lat - 24.95) < 1e-3 and abs(br_lon - 46.90) < 1e-3 and abs(br_lat - 24.55) < 1e-3
