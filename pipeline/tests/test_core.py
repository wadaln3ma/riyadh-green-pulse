import numpy as np
import pytest

from pulse import core


def test_baseline_offset_only_from_04_00():
    assert core.baseline_offset("03.01") == 0
    assert core.baseline_offset("04.00") == 1000
    assert core.baseline_offset("05.09") == 1000
    assert core.baseline_offset(None) == 0
    assert core.baseline_offset("n/a") == 0


def test_offset_removal_gives_the_same_ndvi_before_and_after_2022():
    red, nir = np.array([[800]], "uint16"), np.array([[2400]], "uint16")
    old = core.ndvi(core.s2_reflectance(red, 0), core.s2_reflectance(nir, 0))
    new = core.ndvi(core.s2_reflectance(red + 1000, 1000), core.s2_reflectance(nir + 1000, 1000))
    assert old[0, 0] == pytest.approx(0.5)
    assert new[0, 0] == pytest.approx(old[0, 0])
    # ...and ignoring the offset would understate it badly
    wrong = core.ndvi(core.s2_reflectance(red + 1000, 0), core.s2_reflectance(nir + 1000, 0))
    assert wrong[0, 0] < 0.33


def test_ndvi_handles_no_data():
    r = core.s2_reflectance(np.array([0, 500], "uint16"), 0)
    n = core.s2_reflectance(np.array([0, 500], "uint16"), 0)
    v = core.ndvi(r, n)
    assert np.isnan(v[0]) and v[1] == 0


def test_cloud_masks():
    assert core.s2_clear(np.array([0, 3, 4, 5, 6, 7, 8, 9, 10, 11])).tolist() == [False, False, True, True, True, True, False, False, False, False]
    clear = 1 << 6  # QA "clear" flag; bits 0-4 are fill, dilated cloud, cirrus, cloud, shadow
    qa = np.array([clear, clear | 1 << 1, clear | 1 << 2, 1 << 3, 1 << 4, 1, clear | 1 << 7], "uint16")
    assert core.landsat_clear(qa).tolist() == [True, False, False, False, False, False, True]


def test_landsat_scaling():
    # 49488 is 45 °C, typical of a Riyadh summer surface at Landsat's late-morning pass
    t = core.landsat_celsius(np.array([0, 49488], "uint16"))
    assert np.isnan(t[0])
    assert t[1] == pytest.approx(45.0, abs=0.01)


def test_median_needs_enough_clear_looks():
    s = np.full((5, 1, 2), np.nan, "float32")
    s[:, 0, 0] = [0.1, 0.2, 0.3, 0.9, np.nan]
    s[:2, 0, 1] = [0.5, 0.6]
    m = core.robust_median(s, min_obs=3)
    assert m[0, 0] == pytest.approx(0.25) and np.isnan(m[0, 1])


def test_block_means_drop_sparse_blocks():
    a = np.arange(16, dtype="float32").reshape(4, 4)
    a[2:, 2:] = np.nan
    m = core.block_means(a, 2)
    assert m.shape == (2, 2)
    assert m[0, 0] == pytest.approx(np.mean([0, 1, 4, 5]))
    assert np.isnan(m[1, 1])


def test_colorize_is_transparent_for_missing_values():
    stops = [(0, (0, 0, 0, 0)), (1, (255, 255, 255, 255))]
    rgba = core.colorize(np.array([[np.nan, 0.5, 2.0]]), stops, 0, 1)
    assert rgba[0, 0].tolist() == [0, 0, 0, 0]
    assert rgba[0, 1].tolist() == [128, 128, 128, 128]
    assert rgba[0, 2].tolist() == [255, 255, 255, 255]


def test_trend_and_shares():
    assert core.trend_per_year([2017, 2018, 2019, 2020], [1, 3, 5, float("nan")]) == pytest.approx(2)
    assert np.isnan(core.trend_per_year([2017, 2018], [1, 2]))
    a = np.array([0.1, 0.3, 0.5, np.nan])
    assert core.share_above(a, 0.2) == pytest.approx(2 / 3)


def test_haversine():
    assert core.haversine_m(0, 0, 1, 0) == pytest.approx(111195.08, abs=0.01)
