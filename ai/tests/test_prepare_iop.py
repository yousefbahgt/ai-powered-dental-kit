"""IOP-Compass converter test on a tiny fake zip with the real file layout and JSON keys."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import cv2
import numpy as np

from dentalai.toothmap.prepare_iop import prepare

FDI_BY_VIEW = {"Center": [11, 21, 31, 41], "Left": [23, 24, 33, 34], "Right": [13, 14, 43, 44],
               "Upper": [16, 11, 21, 26], "Down": [36, 31, 41, 46]}


def _fake_zip(path: Path, n_patients: int = 10, W: int = 2000, H: int = 1500) -> None:
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("IOP-Compass-v3/README.txt", "fake")
        for p in range(1, n_patients + 1):
            for view, fdis in FDI_BY_VIEW.items():
                img = np.full((H, W, 3), 120, np.uint8)
                teeth = []
                for k, fdi in enumerate(fdis):
                    x0, y0 = 200 + k * 400, 500
                    poly = [[x0, y0], [x0 + 300, y0], [x0 + 300, y0 + 400], [x0, y0 + 400]]
                    cv2.fillPoly(img, [np.array(poly)], (230, 230, 230))
                    teeth.append({"FDI_NUM": str(fdi), "class_name": "tooth", "pixel_area": 120000,
                                  "contour": poly, "contours": [poly], "contour_count": 1})
                teeth.append({"FDI_NUM": "x", "contour": [[0, 0], [1, 1], [2, 0]]})  # broken entry
                ok, png = cv2.imencode(".png", img)
                base = f"IOP-Compass-v3/Patient_{p}/IOP_{view}_{p}"
                z.writestr(base + ".png", png.tobytes())
                z.writestr(base + ".json", json.dumps({"patient_id": f"patient_{p}", "teeth": teeth}))


def test_prepare_iop(tmp_path: Path) -> None:
    zp = tmp_path / "iop.zip"
    _fake_zip(zp)
    cfg = {"seed": 42, "train": 0.7, "val": 0.15, "test": 0.15, "max_side": 640}
    r = prepare(zp, tmp_path / "out", cfg, splits_dir=tmp_path / "splits", workers=1)
    assert r["images"] == 50 and r["patients"] == 10 and r["errors"] == 0
    assert r["problems"]["non_numeric_fdi"] == 50
    assert r["classes"] == ["11", "13", "14", "16", "21", "23", "24", "26", "31", "33", "34", "36", "41", "43", "44", "46"]
    assert r["quadrants_by_view"]["left"] == {2: 20, 3: 20}
    img = cv2.imread(str(next((tmp_path / "out" / "images").rglob("*.jpg"))))
    assert max(img.shape[:2]) == 640
    line = next((tmp_path / "out" / "labels").rglob("*.txt")).read_text().splitlines()[0].split()
    vals = [float(v) for v in line[1:]]
    assert all(0 <= v <= 1 for v in vals) and len(vals) == 8
    # patient-disjoint splits, relative to images/
    sp = {s: (tmp_path / "splits" / f"{s}.txt").read_text().split() for s in ("train", "val", "test")}
    pid = lambda rel: rel.split("/")[0]  # noqa: E731
    assert not ({pid(x) for x in sp["train"]} & {pid(x) for x in sp["test"]})
    assert all((tmp_path / "out" / "images" / x).exists() for x in sp["val"])
    # GT masks only for val/test, values are FDI numbers
    gts = list((tmp_path / "out" / "gt_masks").glob("*.png"))
    assert len(gts) == 5 * (len(sp["val"]) + len(sp["test"])) // 5
    vals = set(np.unique(cv2.imread(str(gts[0]), cv2.IMREAD_UNCHANGED)).tolist()) - {0}
    assert vals and all(11 <= v <= 48 for v in vals)
    assert (tmp_path / "out" / "toothmap_train.yaml").exists()
    tcfg = __import__("yaml").safe_load(open(tmp_path / "out" / "toothmap_train.yaml"))
    assert tcfg["augment"]["fliplr"] == 0.0 and tcfg["task"] == "segment"
