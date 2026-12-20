"""Task 3.3: pick the caries score thresholds on the VAL set and write configs/thresholds.yaml.

    t_low   highest threshold that still reaches the target recall (findings below it are dropped)
    t_med   lowest threshold >= t_low whose precision reaches target_precision_med
    t_high  lowest threshold >= t_med whose precision reaches target_precision_high

Matching is lesion level at IoU >= 0.3 because caries borders are fuzzy; mAP@0.5 is reported as
well so numbers can be compared with papers.

Inputs:
    --pred-dir   Contract 3 json files, one per image, mirroring the list paths (from findings.infer --list)
    --list       data/splits/val.txt (test.txt is refused)
    --images-root / --labels-root   YOLO layout to read GT boxes or polygons

Usage:
    python -m dentalai.eval.choose_thresholds --pred-dir preds/val --list data/splits/val.txt \
        --images-root data/processed/images --labels-root data/processed/labels
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

from dentalai.common import load_config, read_json, save_yaml, write_json


def box_iou(a: list[float], b: list[float]) -> float:
    """IoU of two [x1, y1, x2, y2] boxes."""
    ix1, iy1, ix2, iy2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def read_yolo_gt(label_file: Path, w: int, h: int) -> list[list[float]]:
    """GT boxes in pixels from a YOLO txt (polygon rows are reduced to their bounding box)."""
    if not label_file.exists():
        return []
    out = []
    for line in label_file.read_text().splitlines():
        t = line.split()
        if len(t) < 5:
            continue
        v = [float(x) for x in t[1:]]
        if len(v) == 4:
            xc, yc, bw, bh = v
            out.append([(xc - bw / 2) * w, (yc - bh / 2) * h, (xc + bw / 2) * w, (yc + bh / 2) * h])
        else:
            xs, ys = v[0::2], v[1::2]
            out.append([min(xs) * w, min(ys) * h, max(xs) * w, max(ys) * h])
    return out


def match(preds: list[tuple[str, float, list[float]]], gts: dict[str, list[list[float]]], iou_thr: float) -> tuple[np.ndarray, np.ndarray, int]:
    """Greedy matching in score order. Returns (scores, tp flags) sorted by score desc, and #GT."""
    order = sorted(range(len(preds)), key=lambda i: -preds[i][1])
    used = {k: [False] * len(v) for k, v in gts.items()}
    scores, tps = [], []
    for i in order:
        img, s, box = preds[i]
        best, bj = 0.0, -1
        for j, g in enumerate(gts.get(img, [])):
            if used[img][j]:
                continue
            iou = box_iou(box, g)
            if iou > best:
                best, bj = iou, j
        hit = best >= iou_thr and bj >= 0
        if hit:
            used[img][bj] = True
        scores.append(s)
        tps.append(hit)
    return np.array(scores), np.array(tps, bool), sum(len(v) for v in gts.values())


def pr_curve(scores: np.ndarray, tps: np.ndarray, n_gt: int) -> tuple[np.ndarray, np.ndarray]:
    """Cumulative precision and recall at each score cut-off (scores sorted desc)."""
    tp = np.cumsum(tps)
    fp = np.cumsum(~tps)
    prec = tp / np.maximum(tp + fp, 1)
    rec = tp / max(n_gt, 1)
    return prec, rec


def average_precision(prec: np.ndarray, rec: np.ndarray) -> float:
    """All-point interpolated AP (VOC 2010+ style)."""
    if len(prec) == 0:
        return 0.0
    mrec = np.concatenate([[0.0], rec, [1.0]])
    mpre = np.concatenate([[1.0], prec, [0.0]])
    for i in range(len(mpre) - 2, -1, -1):
        mpre[i] = max(mpre[i], mpre[i + 1])
    idx = np.where(mrec[1:] != mrec[:-1])[0]
    return float(np.sum((mrec[idx + 1] - mrec[idx]) * mpre[idx + 1]))


def choose(scores: np.ndarray, prec: np.ndarray, rec: np.ndarray, cfg: dict[str, Any]) -> dict[str, Any]:
    """Pick t_low, t_med, t_high from the PR points. Notes explain any target that was not reached."""
    notes = []
    tr = float(cfg.get("target_recall", 0.9))
    pm, ph = float(cfg.get("target_precision_med", 0.6)), float(cfg.get("target_precision_high", 0.8))
    if len(scores) == 0:
        return {"t_low": 0.5, "t_med": 0.6, "t_high": 0.7, "notes": ["no predictions on val"]}
    ok = np.where(rec >= tr)[0]
    if len(ok):
        i_low = int(ok[0])  # first (highest-score) cut-off that reaches the recall target
    else:
        i_low = len(scores) - 1
        notes.append(f"target recall {tr} not reachable; max recall is {rec[-1]:.3f}")
    t_low = float(scores[i_low])

    def first_with_precision(target: float, upto: int) -> int | None:
        # walk from high scores down to i_low, pick the lowest threshold meeting the target
        cand = [i for i in range(0, upto + 1) if prec[i] >= target]
        return max(cand) if cand else None

    i_med = first_with_precision(pm, i_low)
    if i_med is None:
        i_med = i_low
        notes.append(f"precision {pm} not reachable above t_low; t_med = t_low")
    i_high = first_with_precision(ph, i_med)
    if i_high is None:
        i_high = i_med
        notes.append(f"precision {ph} not reachable above t_med; t_high = t_med")
    return {
        "t_low": round(t_low, 4), "t_med": round(float(scores[i_med]), 4), "t_high": round(float(scores[i_high]), 4),
        "at_t_low": {"precision": round(float(prec[i_low]), 3), "recall": round(float(rec[i_low]), 3)},
        "at_t_med": {"precision": round(float(prec[i_med]), 3), "recall": round(float(rec[i_med]), 3)},
        "at_t_high": {"precision": round(float(prec[i_high]), 3), "recall": round(float(rec[i_high]), 3)},
        "notes": notes,
    }


def load_val(pred_dir: Path, list_file: Path, images_root: Path, labels_root: Path) -> tuple[list, dict]:
    """Read predictions and GT for every image in the list."""
    if list_file.name == "test.txt":
        raise SystemExit("Thresholds are chosen on val only. Refusing test.txt.")
    preds, gts = [], {}
    for rel in list_file.read_text(encoding="utf-8").split():
        with Image.open(images_root / rel) as im:
            w, h = im.size
        gts[rel] = read_yolo_gt(labels_root / Path(rel).with_suffix(".txt"), w, h)
        pf = pred_dir / Path(rel).with_suffix(".json")
        if pf.exists():
            for f in read_json(pf)["findings"]:
                preds.append((rel, float(f["score"]), f["bbox"]))
    return preds, gts


def run(preds: list, gts: dict, cfg: dict[str, Any], out_dir: Path, thresholds_path: Path | None) -> dict[str, Any]:
    """Compute curves, choose thresholds, write plot + yaml. Returns the result dict."""
    out_dir.mkdir(parents=True, exist_ok=True)
    s3, t3, n_gt = match(preds, gts, float(cfg.get("iou_match", 0.3)))
    p3, r3 = pr_curve(s3, t3, n_gt)
    s5, t5, _ = match(preds, gts, 0.5)
    p5, r5 = pr_curve(s5, t5, n_gt)
    res = choose(s3, p3, r3, cfg)
    res.update({"ap_iou0.3": round(average_precision(p3, r3), 4), "map50": round(average_precision(p5, r5), 4),
                "n_gt": n_gt, "n_pred": len(preds), "source": "val", "iou_match": float(cfg.get("iou_match", 0.3))})
    fig, ax = plt.subplots(figsize=(5, 4))
    ax.plot(r3, p3, label=f"IoU 0.3 (AP {res['ap_iou0.3']:.2f})")
    ax.plot(r5, p5, label=f"IoU 0.5 (AP {res['map50']:.2f})", alpha=0.7)
    for k, c in (("t_low", "tab:green"), ("t_med", "tab:orange"), ("t_high", "tab:red")):
        pt = res.get(f"at_{k}")
        if pt:
            ax.scatter([pt["recall"]], [pt["precision"]], color=c, zorder=3, label=f"{k}={res[k]}")
    ax.set_xlabel("recall")
    ax.set_ylabel("precision")
    ax.set_xlim(0, 1.02)
    ax.set_ylim(0, 1.02)
    ax.legend(fontsize=7)
    ax.set_title("Caries PR curve (val)")
    fig.tight_layout()
    fig.savefig(out_dir / "pr_curve_val.png", dpi=130)
    plt.close(fig)
    write_json(res, out_dir / "thresholds_val.json")
    if thresholds_path:
        save_yaml({"t_low": res["t_low"], "t_med": res["t_med"], "t_high": res["t_high"], "source": "val",
                   "map50_val": res["map50"], "notes": res["notes"]}, thresholds_path)
    return res


def main() -> None:
    """CLI entry point."""
    ap = argparse.ArgumentParser(description="Choose caries thresholds on val (Task 3.3).")
    ap.add_argument("--pred-dir", required=True)
    ap.add_argument("--list", required=True)
    ap.add_argument("--images-root", required=True)
    ap.add_argument("--labels-root", required=True)
    ap.add_argument("--out", default="outputs/thresholds")
    ap.add_argument("--config", default="configs/choose_thresholds.yaml")
    ap.add_argument("--write", default="configs/thresholds.yaml")
    args = ap.parse_args()
    preds, gts = load_val(Path(args.pred_dir), Path(args.list), Path(args.images_root), Path(args.labels_root))
    res = run(preds, gts, load_config(args.config), Path(args.out), Path(args.write))
    print(res)


if __name__ == "__main__":
    main()
