"""Tests for Task 0.2 (dataset audit)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from dentalai.audit.audit_dataset import patient_id_candidates, run_audit
from dentalai.common import load_config

CFG = load_config(Path(__file__).resolve().parents[1] / "configs" / "audit.yaml")


def test_yolo_box_counts_and_defects(yolo_box_ds: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    s = run_audit(yolo_box_ds, out, CFG)
    assert s["formats"].get("yolo")
    assert s["images"]["total"] == 12  # .JPG counted too
    assert s["images"]["without_label_entry"] == 1
    assert s["images"]["labelled_but_empty"] == 1
    assert s["images"]["orphan_labels"] == 1
    assert s["issues"]["by_type"].get("malformed_line") == 1
    assert s["issues"]["by_type"].get("coord_out_of_range") == 1
    assert s["annotations"]["by_kind"] == {"box": s["annotations"]["total"]}
    assert s["classes"][0]["cls"] == "caries"
    assert s["modality"]["grayscale_fraction"] == 0.0
    assert s["patient_ids"]["best_pattern"] is None  # only 4 patients: below min_patient_ids
    for f in ("audit_report.md", "audit_stats.json", "label_grid_50.png", "issues.csv",
              "patient_id_candidates.csv", "image_dimensions.csv", "box_area_ratios.csv"):
        assert (out / f).exists(), f


def test_yolo_polygons(yolo_poly_ds: Path, tmp_path: Path) -> None:
    s = run_audit(yolo_poly_ds, tmp_path / "o", CFG)
    assert s["annotations"]["by_kind"].get("polygon", 0) == s["annotations"]["total"] > 0
    assert s["images"]["without_label_entry"] == 0


def test_coco_with_size_mismatch(coco_ds: Path, tmp_path: Path) -> None:
    s = run_audit(coco_ds, tmp_path / "o", CFG)
    assert s["formats"].get("coco") == 1
    assert s["annotations"]["by_kind"].get("polygon", 0) > 0
    assert s["issues"]["by_type"].get("size_mismatch") == 1
    issues = pd.read_csv(tmp_path / "o" / "issues.csv")
    assert issues["detail"].str.contains("EXIF").any()


def test_voc(voc_ds: Path, tmp_path: Path) -> None:
    s = run_audit(voc_ds, tmp_path / "o", CFG)
    assert s["formats"].get("voc") == 6
    assert s["annotations"]["total"] == 12


def test_masks(mask_ds: Path, tmp_path: Path) -> None:
    s = run_audit(mask_ds, tmp_path / "o", CFG)
    assert s["formats"].get("mask") == 6
    assert s["images"]["total"] == 6  # mask PNGs are not counted as photos
    assert s["annotations"]["total"] >= 6


def test_xray_flagged(xray_ds: Path, tmp_path: Path) -> None:
    s = run_audit(xray_ds, tmp_path / "o", CFG)
    assert s["modality"]["grayscale_fraction"] == 1.0
    assert any("X-ray" in h for h in s["gate_hints"])


def test_exif_detected(exif_ds: Path, tmp_path: Path) -> None:
    s = run_audit(exif_ds, tmp_path / "o", CFG)
    assert s["exif"]["rotated_images"] == 1
    # the displayed size is used: 480x360 photo rotated by 90 degrees becomes 360x480
    dims = pd.read_csv(tmp_path / "o" / "image_dimensions.csv")
    assert (dims.width.iloc[0], dims.height.iloc[0]) == (360, 480)


def test_patient_id_patterns() -> None:
    rels = ["P001_front.jpg", "P001_left.jpg", "P002_front.jpg", "P002_left.jpg"]
    df, summ = patient_id_candidates(rels, [r"(?P<pid>(?:patient|pt|p)[_-]?\d+)"], min_ids=2)
    assert summ.iloc[0]["unique_ids"] == 2
    assert bool(summ.iloc[0]["plausible"])
