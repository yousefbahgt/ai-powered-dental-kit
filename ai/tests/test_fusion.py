"""Task 4.1 tests on hand-drawn numpy masks."""

from __future__ import annotations

import numpy as np

from dentalai.common import mask_to_rle
from dentalai.fusion.fuse import fuse_session

CFG = {"min_overlap": 0.3, "second_tooth_overlap": 0.35, "min_visible_area_px": 100}
THR = {"t_low": 0.2, "t_med": 0.5, "t_high": 0.8}


def _tmap() -> np.ndarray:
    m = np.zeros((100, 200), np.uint8)
    m[20:80, 10:50] = 11   # 2400 px
    m[20:80, 50:90] = 21
    m[20:80, 120:160] = 22
    return m


def _f(bbox, score=0.9, rle=None):
    return {"cls": "caries", "score": score, "bbox": bbox, "mask_rle": rle}


def test_single_tooth() -> None:
    chart, log = fuse_session({"front": {"toothmap": _tmap(), "findings": {"findings": [_f([20, 30, 30, 40])]}}}, CFG, THR)
    assert chart["teeth"]["11"]["status"] == "suspicious"
    assert chart["teeth"]["11"]["level"] == "high"
    assert chart["teeth"]["21"]["status"] == "no_finding"
    assert log["assigned"][0]["teeth"] == [11]


def test_between_two_teeth() -> None:
    chart, log = fuse_session({"front": {"toothmap": _tmap(), "findings": {"findings": [_f([40, 30, 60, 40])]}}}, CFG, THR)
    assert sorted(log["assigned"][0]["teeth"]) == [11, 21]
    assert chart["teeth"]["11"]["status"] == chart["teeth"]["21"]["status"] == "suspicious"


def test_outside_teeth_is_unassigned() -> None:
    chart, log = fuse_session({"front": {"toothmap": _tmap(), "findings": {"findings": [_f([95, 85, 115, 99])]}}}, CFG, THR)
    assert log["unassigned_count"] == 1
    assert chart["summary"]["suspicious"] == 0


def test_same_tooth_two_views_counted_once() -> None:
    views = {
        "front": {"toothmap": _tmap(), "findings": {"findings": [_f([20, 30, 30, 40], 0.6)]}},
        "upper": {"toothmap": _tmap(), "findings": {"findings": [_f([15, 25, 25, 35], 0.85)]}},
    }
    chart, _ = fuse_session(views, CFG, THR)
    t = chart["teeth"]["11"]
    assert t["views"] == ["front", "upper"] and t["max_score"] == 0.85 and t["level"] == "high"
    assert chart["summary"]["suspicious"] == 1


def test_never_seen_tooth_is_not_visible() -> None:
    chart, _ = fuse_session({"front": {"toothmap": _tmap(), "findings": {"findings": []}}}, CFG, THR)
    assert chart["teeth"]["36"]["status"] == "not_visible"
    assert chart["teeth"]["22"]["status"] == "no_finding"
    assert len(chart["teeth"]) == 32


def test_below_t_low_dropped_and_mask_used() -> None:
    m = np.zeros((100, 200), bool)
    m[30:40, 125:135] = True  # inside tooth 22, while its bbox claims tooth 11
    f_mask = _f([10, 20, 50, 80], 0.55, mask_to_rle(m))
    f_low = _f([20, 30, 30, 40], 0.1)
    chart, log = fuse_session({"front": {"toothmap": _tmap(), "findings": {"findings": [f_mask, f_low]}}}, CFG, THR)
    assert chart["teeth"]["22"]["status"] == "suspicious" and chart["teeth"]["22"]["level"] == "medium"
    assert chart["teeth"]["11"]["status"] == "no_finding"
    assert log["below_t_low"] == 1
