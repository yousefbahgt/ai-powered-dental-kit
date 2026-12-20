"""Tests for the dataset preparation step, on a layout that mimics the 6,313-image dataset."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pandas as pd

from dentalai.audit.audit_dataset import run_audit
from dentalai.audit.prepare_yolo import clean_label, prepare, view_from_path
from dentalai.common import load_config

ROOT = Path(__file__).resolve().parents[1]
VIEWS6313 = ["Frontal", "Right_Lateral", "Left_Lateral", "Maxillary_Occlusal", "Mandibular"]


def _make(root: Path, n_patients: int = 30) -> tuple[Path, Path]:
    img, lab = root / "images", root / "labels"
    rng = np.random.default_rng(0)
    for p in range(n_patients):
        sub = "retractors" if p % 2 else "no_retractors"
        for v in VIEWS6313:
            name = f"anonymous_003-007-{1000 + p}-0{p % 2}_17310{p:05d}_{v}_View"
            (img / sub / v).mkdir(parents=True, exist_ok=True)
            (lab / sub / v).mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(img / sub / v / f"{name}.jpg"), rng.integers(0, 255, (40, 60, 3), dtype=np.uint8))
            lines = [f"{p % 2} 0.5 0.5 0.1 0.1"] if p % 3 else []
            (lab / sub / v / f"{name}.txt").write_text("\n".join(lines) + "\n" if lines else "")
    for k in range(10):  # pilot: no patient id
        (img / "pilot" / "Frontal").mkdir(parents=True, exist_ok=True)
        (lab / "pilot" / "Frontal").mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(img / "pilot" / "Frontal" / f"anonymous-frontalView-17272{k}.jpg"), np.zeros((40, 60, 3), np.uint8))
        (lab / "pilot" / "Frontal" / f"anonymous-frontalView-17272{k}.txt").write_text("0 0.4 0.4 0.1 0.1\n")
    # one broken label (y = 1.74) -> whole image dropped
    bad = next((lab / "retractors" / "Frontal").glob("*.txt"))
    bad.write_text("0 0.2 1.74 0.28 0.29\n0 0.5 0.5 0.1 0.1\n")
    return img, lab


def test_prepare_6313_like(tmp_path: Path) -> None:
    img, lab = _make(tmp_path / "ds")
    cfg = load_config(ROOT / "configs" / "prepare_6313.yaml")
    r = prepare(img, lab, cfg, tmp_path / "proc", tmp_path / "splits")
    assert r["dropped"] == {"coord_out_of_range": 1}
    assert r["images_kept"] == 30 * 5 + 10 - 1
    assert r["train_only_images"] == 10
    assert set(r["views"]) == {"front", "right", "left", "upper", "lower"}
    meta = pd.read_csv(tmp_path / "proc" / "metadata.csv")
    assert (meta[meta.subset == "pilot"].split == "train").all()
    per_patient = meta[~meta.train_only].groupby("patient_id").split.nunique()
    assert (per_patient == 1).all()  # one split per patient
    labels = "".join(p.read_text() for p in (tmp_path / "proc" / "labels").rglob("*.txt"))
    assert all(ln.startswith("0 ") for ln in labels.splitlines())  # class 1 (d) merged into 0
    assert {"train.txt", "val.txt", "test.txt"} <= {p.name for p in (tmp_path / "splits").iterdir()}


def test_clean_label_rules() -> None:
    assert clean_label(["0 0.5 0.5 0.1 0.1", "2 0.5 0.5 0.1 0.1"], {0: 0})[0] == ["0 0.500000 0.500000 0.100000 0.100000"]
    assert clean_label(["0 0.5 1.7 0.1 0.1"], {0: 0}) == (None, "coord_out_of_range")
    assert clean_label(["0 0.5"], {0: 0}) == (None, "malformed_line")


def test_view_aliases() -> None:
    assert view_from_path("retractors/Maxillary_Occlusal/x.jpg") == "upper"
    assert view_from_path("pilot/Mandibular/x.jpg") == "lower"
    assert view_from_path("a/Frontal/x.jpg") == "front"


def test_audit_counts_one_format_only(tmp_path: Path, coco_ds: Path) -> None:
    # add YOLO labels that describe the same boxes as the COCO file
    for im in (coco_ds / "images").rglob("*.jpg"):
        (im.with_suffix(".txt")).write_text("0 0.5 0.5 0.1 0.1\n")
    s = run_audit(coco_ds, tmp_path / "o", load_config(ROOT / "configs" / "audit.yaml"))
    assert s["formats_parsed"] == ["yolo"]
    assert s["annotations"]["total"] == 6  # one box per image, not YOLO + COCO together
