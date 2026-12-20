"""Tests for Task 0.3 (duplicates) and Task 1.5 (converters + splits)."""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from dentalai.audit.convert import (
    assert_no_patient_leak,
    coco_to_yolo,
    make_patient_splits,
    patient_ids_from_regex,
    sam_pseudo_masks,
    yolo_to_coco,
)
from dentalai.audit.find_duplicates import group_near_duplicates
from dentalai.audit.find_duplicates import run as run_dups


def test_duplicates_and_leak(yolo_box_ds: Path, tmp_path: Path) -> None:
    imgs = yolo_box_ds / "images"
    src = sorted(imgs.glob("P001_*"))[0]
    # an augmented copy: slight brightness change, re-encoded, different name
    img = cv2.imread(str(src))
    cv2.imwrite(str(imgs / "aug_copy_of_P001.jpg"), cv2.convertScaleAbs(img, alpha=1.05, beta=3))
    splits = tmp_path / "splits"
    splits.mkdir()
    (splits / "train.txt").write_text(f"images/{src.name}\n")
    (splits / "test.txt").write_text("images/aug_copy_of_P001.jpg\n")
    s = run_dups(yolo_box_ds, tmp_path / "d", {"hash_size": 8, "hamming_threshold": 6,
                                                "splits_dir": str(splits), "preview_groups": 5})
    assert s["duplicate_groups"] >= 1
    assert s["train_test_leaks"] == 1
    assert (tmp_path / "d" / "duplicate_groups.png").exists()


def test_group_union_find() -> None:
    h = np.array([0b0000, 0b0001, 0b1111_0000_0000, 0b0011], dtype=object)
    g = group_near_duplicates(h, threshold=1)
    assert g[0] == g[1] == g[3]  # 0-1 distance 1, 1-3 distance 1 (transitive)
    assert g[2] != g[0]


def test_coco_yolo_round_trip(tmp_path: Path) -> None:
    img = np.zeros((100, 200, 3), np.uint8)
    (tmp_path / "images").mkdir()
    cv2.imwrite(str(tmp_path / "images" / "a.jpg"), img)
    coco = {"images": [{"id": 1, "file_name": "a.jpg", "width": 200, "height": 100}],
            "annotations": [{"id": 1, "image_id": 1, "category_id": 7, "bbox": [20, 10, 40, 30],
                             "segmentation": [], "area": 1200, "iscrowd": 0}],
            "categories": [{"id": 7, "name": "caries"}]}
    json.dump(coco, open(tmp_path / "c.json", "w"))
    r = coco_to_yolo(tmp_path / "c.json", tmp_path / "labels")
    assert r["names"] == ["caries"]
    yolo_to_coco(tmp_path / "images", tmp_path / "labels", r["names"], tmp_path / "back.json")
    back = json.load(open(tmp_path / "back.json"))
    assert back["annotations"][0]["bbox"] == pytest.approx([20, 10, 40, 30], abs=0.05)
    assert back["categories"][0]["name"] == "caries"


def test_sam_pseudo_masks_with_fake_predictor(yolo_box_ds: Path, tmp_path: Path) -> None:
    calls = {"n": 0}

    def fake(image: np.ndarray, box: list[float]) -> np.ndarray:
        calls["n"] += 1
        m = np.zeros(image.shape[:2], np.uint8)
        cx, cy = int((box[0] + box[2]) / 2), int((box[1] + box[3]) / 2)
        r = int((box[2] - box[0]) / 2)
        # every 3rd call returns a tiny mask -> must be flagged
        cv2.circle(m, (cx, cy), r if calls["n"] % 3 else 1, 1, -1)
        return m.astype(bool)

    df = sam_pseudo_masks(yolo_box_ds / "images", yolo_box_ds / "labels", tmp_path / "seg",
                          {"review_min_ratio": 0.3, "review_max_ratio": 0.95}, predictor=fake)
    assert len(df) > 0 and df.needs_review.any() and (~df.needs_review).any()
    any_poly = any(len(line.split()) > 5 for f in (tmp_path / "seg").glob("*.txt") for line in f.read_text().splitlines())
    assert any_poly


def test_patient_split_no_leak() -> None:
    images = [f"P{p:03d}_{v}.jpg" for p in range(1, 41) for v in ("front", "left", "right")]
    groups = patient_ids_from_regex(images, r"(?P<pid>P\d+)")
    s = make_patient_splits(images, groups, {"seed": 42, "val": 0.15, "test": 0.15})
    assert sum(len(v) for v in s.values()) == len(images)
    assert all(len(v) > 0 for v in s.values())
    pid = dict(zip(images, groups, strict=False))
    for a in s:
        for b in s:
            if a < b:
                assert not ({pid[i] for i in s[a]} & {pid[i] for i in s[b]})


def test_leak_detector_fires() -> None:
    with pytest.raises(AssertionError):
        assert_no_patient_leak({"train": ["a1"], "test": ["a2"]}, {"a1": "A", "a2": "A"})


def test_split_rejects_missing_ids() -> None:
    with pytest.raises(ValueError):
        make_patient_splits(["x.jpg", "y.jpg"], ["A", None], {"seed": 1})
