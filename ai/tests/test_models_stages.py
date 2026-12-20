"""Tests for Phase 2 and 3 code that runs without real weights."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest
from dentalai.common import read_json, write_json
from dentalai.eval.choose_thresholds import average_precision, choose, match, pr_curve
from dentalai.eval.choose_thresholds import run as run_thr
from dentalai.eval.eval_toothmap import compare_masks, evaluate
from dentalai.findings.infer import CariesDetector
from dentalai.findings.train import build_data_yaml
from dentalai.synth import make_view
from dentalai.toothmap.infer import ToothMapper


def _mock_session(tmp_path: Path, view: str = "right") -> Path:
    s = make_view(view, np.random.default_rng(1), (640, 480), {16})
    img = tmp_path / f"{view}.jpg"
    cv2.imwrite(str(img), s.image)
    tm = s.toothmap.copy()
    tm[5:15, 5:15] = 21  # wrong-quadrant blob, larger than min_area? no: 100 px, removed
    tm[400:440, 20:60] = 26  # 1600 px region of quadrant 2 in a right view -> warning
    cv2.imwrite(str(tmp_path / f"{view}.toothmap.png"), tm)
    write_json({"findings": [{"bbox": c["bbox"], "score": 0.8} for c in s.caries]}, tmp_path / f"{view}.caries.json")
    return img


def test_toothmapper_mock_postprocess(tmp_path: Path) -> None:
    img = _mock_session(tmp_path)
    mapper = ToothMapper({"backend": "mock", "min_area_px": 400})
    mask, teeth = mapper.run(img, "right", tmp_path / "out")
    fdis = {t["fdi"] for t in teeth}
    assert {17, 16, 15, 14, 13, 47, 46, 45, 44, 43} <= fdis
    assert 21 not in fdis  # tiny region removed
    js = read_json(tmp_path / "out" / "toothmap_right.json")
    assert any("26" in w and "unexpected" in w for w in js["warnings"])
    assert (tmp_path / "out" / "toothmap_right.png").exists()


def test_toothmapper_rejects_bad_view(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        ToothMapper({"backend": "mock"}).run(tmp_path / "x.jpg", "side")


def test_compare_masks_numbering() -> None:
    gt = np.zeros((50, 100), np.uint8)
    gt[10:40, 5:25] = 11
    gt[10:40, 30:50] = 21
    gt[10:40, 60:80] = 22
    pred = gt.copy()
    pred[gt == 21] = 22  # wrong number
    pred[gt == 22] = 0  # missed
    pred[45:50, 90:100] = 23  # false tooth
    m, rows = compare_masks(pred, gt, 0.5)
    r = {x["gt_fdi"]: x for x in rows}
    assert r[11]["number_correct"] and r[21]["matched"] and not r[21]["number_correct"]
    assert not r[22]["matched"]
    assert m["false_teeth"] == 1


def test_evaluate_folders(tmp_path: Path) -> None:
    (tmp_path / "gt").mkdir()
    (tmp_path / "pred").mkdir()
    s = make_view("front", np.random.default_rng(2), (320, 240))
    cv2.imwrite(str(tmp_path / "gt" / "P1_front.png"), s.toothmap)
    cv2.imwrite(str(tmp_path / "pred" / "P1_front.png"), s.toothmap)
    out = evaluate(tmp_path / "pred", tmp_path / "gt", tmp_path / "o")
    assert out["mean_dice"] == 1.0 and out["numbering_accuracy_of_detected"] == 1.0
    assert (tmp_path / "o" / "toothmap_eval.md").exists()


def test_caries_mock_contract(tmp_path: Path) -> None:
    img = _mock_session(tmp_path)
    r = CariesDetector({"class_names": ["caries"]}, backend="mock").run(img, "right", tmp_path / "o")
    assert set(r) == {"view", "model", "findings"}
    f = r["findings"][0]
    assert set(f) == {"cls", "score", "bbox", "mask_rle"} and len(f["bbox"]) == 4


def test_build_data_yaml_never_uses_test(tmp_path: Path) -> None:
    root = tmp_path / "proc"
    (root / "images").mkdir(parents=True)
    for n in ("a", "b", "c"):
        cv2.imwrite(str(root / "images" / f"{n}.jpg"), np.zeros((8, 8, 3), np.uint8))
    sp = tmp_path / "splits"
    sp.mkdir()
    (sp / "train.txt").write_text("a.jpg\n")
    (sp / "val.txt").write_text("b.jpg\n")
    (sp / "test.txt").write_text("c.jpg\n")
    y = build_data_yaml({"data_root": str(root), "splits_dir": str(sp), "class_names": ["caries"]}, tmp_path / "run")
    text = "".join(p.read_text() for p in (tmp_path / "run").glob("*"))
    assert "c.jpg" not in text and y.exists()


def test_threshold_selection() -> None:
    gts = {"a": [[0, 0, 10, 10]], "b": [[0, 0, 10, 10]], "c": [[0, 0, 10, 10]], "d": [[0, 0, 10, 10]]}
    preds = [("a", 0.9, [0, 0, 10, 10]), ("b", 0.8, [1, 1, 10, 10]), ("x", 0.7, [0, 0, 5, 5]),
             ("c", 0.4, [0, 0, 9, 9]), ("y", 0.3, [0, 0, 5, 5]), ("d", 0.2, [0, 0, 10, 10])]
    gts.update({"x": [], "y": []})
    s, tp, n = match(preds, gts, 0.3)
    p, r = pr_curve(s, tp, n)
    assert n == 4 and r[-1] == 1.0
    res = choose(s, p, r, {"target_recall": 1.0, "target_precision_med": 0.7, "target_precision_high": 0.95})
    assert res["t_low"] == 0.2
    assert res["t_high"] >= res["t_med"] >= res["t_low"]
    assert 0 < average_precision(p, r) <= 1


def test_threshold_run_writes_yaml(tmp_path: Path) -> None:
    gts = {"a": [[0, 0, 10, 10]]}
    res = run_thr([("a", 0.9, [0, 0, 10, 10])], gts, {"iou_match": 0.3}, tmp_path, tmp_path / "t.yaml")
    assert (tmp_path / "t.yaml").exists() and res["map50"] == 1.0
