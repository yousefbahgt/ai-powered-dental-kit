"""Task 4.2, 4.3, 5.1, 5.2 tests on synthetic sessions with mock backends."""

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

from dentalai.capture.quality import check
from dentalai.capture.tune import tune
from dentalai.common import load_config, read_json
from dentalai.pipeline import run_session
from dentalai.synth import make_view, write_demo_session

ROOT = Path(__file__).resolve().parents[1]


def _pipeline_cfg() -> dict:
    cfg = load_config(ROOT / "configs" / "pipeline.yaml")
    return {k: str(ROOT / v) if isinstance(v, str) and v.startswith("configs/") else v for k, v in cfg.items()}


def test_full_pipeline_mock(tmp_path: Path) -> None:
    gt = write_demo_session(tmp_path / "S1", "S1", "P1", seed=3, caries_teeth={16, 21, 36})
    r = run_session(tmp_path / "S1", _pipeline_cfg(), force=True, toothmap_backend="mock", findings_backend="mock")
    chart = r["chart"]
    susp = {int(k) for k, v in chart["teeth"].items() if v["status"] == "suspicious"}
    assert susp == {16, 21, 36}
    for fdi, label in gt.items():
        if label == "no_caries":
            assert chart["teeth"][str(fdi)]["status"] == "no_finding"
    assert chart["teeth"]["18"]["status"] == "not_visible"  # never drawn in any view
    log = read_json(tmp_path / "S1" / "fusion_log.json")
    assert log["unassigned_count"] == 5 and log["below_t_low"] == 5  # one gum FP and one weak hit per view
    rep = tmp_path / "S1" / "report"
    for f in ("odontogram.png", "odontogram.svg", "report.pdf", "overlay_front.jpg"):
        assert (rep / f).exists() and (rep / f).stat().st_size > 0
    t = read_json(tmp_path / "S1" / "timing.json")
    assert t["total_ms"] > 0


def test_pipeline_cache(tmp_path: Path) -> None:
    write_demo_session(tmp_path / "S2", "S2", seed=4)
    run_session(tmp_path / "S2", _pipeline_cfg(), toothmap_backend="mock", findings_backend="mock")
    t2 = run_session(tmp_path / "S2", _pipeline_cfg(), toothmap_backend="mock", findings_backend="mock")["timing"]
    assert not any(k.startswith("toothmap_") for k in t2)  # cached
    assert "fusion" in t2


def test_quality_gate() -> None:
    cfg = load_config(ROOT / "configs" / "quality.yaml")
    rng = np.random.default_rng(0)
    good = make_view("front", rng, (1600, 1200)).image
    assert check(good, cfg)["passed"]
    blurry = cv2.GaussianBlur(good, (41, 41), 0)
    r = check(blurry, cfg)
    assert not r["passed"] and "blur" in r["reasons"] and r["messages"][0].startswith("الصورة مهزوزة")
    dark = (good * 0.15).astype(np.uint8)
    assert "dark" in check(dark, cfg)["reasons"]
    glare = good.copy()
    glare[:400, :] = 255
    assert "overexposed" in check(glare, cfg)["reasons"]
    small = cv2.resize(good, (640, 480))
    assert "resolution" in check(small, cfg)["reasons"]
    portrait = cv2.rotate(good, cv2.ROTATE_90_CLOCKWISE)
    assert "resolution" not in check(portrait, cfg)["reasons"]


def test_quality_tuning(tmp_path: Path) -> None:
    rng = np.random.default_rng(1)
    (tmp_path / "good").mkdir()
    (tmp_path / "bad").mkdir()
    for i in range(10):
        img = make_view("front", rng, (1600, 1200)).image
        cv2.imwrite(str(tmp_path / "good" / f"g{i}.jpg"), img)
        bad = cv2.GaussianBlur(img, (51, 51), 0) if i % 2 else (img * 0.12).astype(np.uint8)
        cv2.imwrite(str(tmp_path / "bad" / f"b{i}.jpg"), bad)
    cfg, rep = tune(tmp_path / "good", tmp_path / "bad", load_config(ROOT / "configs" / "quality.yaml"))
    assert cfg["_tuned"]["good_pass"] >= 0.8
    assert cfg["_tuned"]["bad_reject"] == 1.0
    assert set(rep.rule) == {"min_blur", "min_brightness", "max_brightness", "max_overexposed"}


def test_app_builds() -> None:
    gr = pytest.importorskip("gradio")
    sys.path.insert(0, str(ROOT / "scripts"))
    from app import build_app

    app = build_app(_pipeline_cfg(), Path("/tmp/sessions_test"), "mock", "mock")
    assert isinstance(app, gr.Blocks)
