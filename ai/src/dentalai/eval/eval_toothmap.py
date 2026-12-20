"""Task 2.2: compare predicted FDI masks with corrected ground-truth FDI masks.

Both folders hold PNGs where each pixel is an FDI number (0 = background) and files are matched by
name. The view is read from the file name (toothmap_front.png, P001_front.png, ...).

Metrics:
    dice          binary tooth-vs-background Dice per image, ignoring numbers
    tooth_dice    Dice between a GT tooth and its best-overlapping predicted region
    numbering     share of matched GT teeth (IoU >= iou_match) whose predicted FDI is correct
    missed        GT teeth with no predicted region at IoU >= iou_match
    false_teeth   predicted regions that match no GT tooth

Usage:
    python -m dentalai.eval.eval_toothmap --pred preds/ --gt gt/ --out outputs/toothmap_eval
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pandas as pd

from dentalai.audit.prepare_yolo import view_from_path
from dentalai.common import df_to_markdown, load_config, tooth_type, write_json


def _view_from_name(name: str) -> str:
    return view_from_path(name) or "unknown"


def compare_masks(pred: np.ndarray, gt: np.ndarray, iou_match: float = 0.5) -> tuple[dict[str, Any], list[dict]]:
    """Compare two FDI masks. Returns (image-level metrics, per-GT-tooth rows)."""
    if pred.shape != gt.shape:
        pred = cv2.resize(pred, (gt.shape[1], gt.shape[0]), interpolation=cv2.INTER_NEAREST)
    pb, gb = pred > 0, gt > 0
    denom = pb.sum() + gb.sum()
    dice = float(2 * (pb & gb).sum() / denom) if denom else 1.0
    pred_ids = [int(v) for v in np.unique(pred) if v != 0]
    gt_ids = [int(v) for v in np.unique(gt) if v != 0]
    matched_pred: set[int] = set()
    rows = []
    for t in gt_ids:
        G = gt == t
        best_p, best_iou, best_dice = None, 0.0, 0.0
        for p in pred_ids:
            P = pred == p
            inter = (G & P).sum()
            if not inter:
                continue
            iou = inter / (G | P).sum()
            if iou > best_iou:
                best_p, best_iou, best_dice = p, float(iou), float(2 * inter / (G.sum() + P.sum()))
        ok = best_iou >= iou_match
        if ok and best_p is not None:
            matched_pred.add(best_p)
        rows.append({"gt_fdi": t, "pred_fdi": best_p if ok else None, "iou": round(best_iou, 4),
                     "tooth_dice": round(best_dice, 4), "matched": ok,
                     "number_correct": bool(ok and best_p == t), "tooth_type": tooth_type(t)})
    false_teeth = [p for p in pred_ids if p not in matched_pred]
    return {"dice": round(dice, 4), "gt_teeth": len(gt_ids), "pred_teeth": len(pred_ids),
            "false_teeth": len(false_teeth), "false_teeth_ids": false_teeth}, rows


def evaluate(pred_dir: str | Path, gt_dir: str | Path, out_dir: str | Path, iou_match: float = 0.5) -> dict[str, Any]:
    """Evaluate every GT file that has a prediction with the same name."""
    pred_dir, gt_dir, out = Path(pred_dir), Path(gt_dir), Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    img_rows, tooth_rows, missing = [], [], []
    for g in sorted(gt_dir.rglob("*.png")):
        rel = g.relative_to(gt_dir)
        p = pred_dir / rel
        if not p.exists():
            missing.append(rel.as_posix())
            continue
        gt = cv2.imread(str(g), cv2.IMREAD_UNCHANGED)
        pr = cv2.imread(str(p), cv2.IMREAD_UNCHANGED)
        m, rows = compare_masks(pr, gt, iou_match)
        view = _view_from_name(rel.as_posix())
        img_rows.append({"file": rel.as_posix(), "view": view, **{k: v for k, v in m.items() if k != "false_teeth_ids"}})
        tooth_rows += [{"file": rel.as_posix(), "view": view, **r} for r in rows]
    idf, tdf = pd.DataFrame(img_rows), pd.DataFrame(tooth_rows)
    idf.to_csv(out / "toothmap_eval_images.csv", index=False)
    tdf.to_csv(out / "toothmap_eval_teeth.csv", index=False)

    def _agg(df: pd.DataFrame, key: str) -> pd.DataFrame:
        if not len(df):
            return pd.DataFrame()
        g = df.groupby(key)
        res = pd.DataFrame({
            "gt_teeth": g.size(),
            "detected": g.matched.mean().round(3),
            "numbering_acc_of_detected": g.apply(lambda d: d.number_correct.sum() / max(d.matched.sum(), 1), include_groups=False).round(3),
            "numbering_acc_overall": g.number_correct.mean().round(3),
            "mean_tooth_dice": g.apply(lambda d: d.loc[d.matched, "tooth_dice"].mean() if d.matched.any() else float("nan"), include_groups=False).round(3),
        }).reset_index()
        return res

    by_view, by_type = _agg(tdf, "view"), _agg(tdf, "tooth_type")
    by_view.to_csv(out / "by_view.csv", index=False)
    by_type.to_csv(out / "by_tooth_type.csv", index=False)
    summary = {
        "images": len(idf),
        "missing_predictions": missing,
        "mean_dice": round(float(idf.dice.mean()), 4) if len(idf) else None,
        "gt_teeth": int(len(tdf)),
        "detected_rate": round(float(tdf.matched.mean()), 4) if len(tdf) else None,
        "numbering_accuracy_of_detected": round(float(tdf.number_correct.sum() / max(tdf.matched.sum(), 1)), 4) if len(tdf) else None,
        "false_teeth": int(idf.false_teeth.sum()) if len(idf) else 0,
        "iou_match": iou_match,
    }
    write_json(summary, out / "toothmap_eval_summary.json")
    md = ["# Tooth map evaluation\n", "| Metric | Value |", "| --- | --- |"]
    md += [f"| {k} | {v} |" for k, v in summary.items() if k != "missing_predictions"]
    md += ["\n## By view\n", df_to_markdown(by_view) if len(by_view) else "-",
           "\n## By tooth type\n", df_to_markdown(by_type) if len(by_type) else "-"]
    (out / "toothmap_eval.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return summary


def main() -> None:
    """CLI entry point."""
    ap = argparse.ArgumentParser(description="Tooth map evaluation (Task 2.2).")
    ap.add_argument("--pred", required=True)
    ap.add_argument("--gt", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--config", default="configs/toothmap.yaml")
    args = ap.parse_args()
    s = evaluate(args.pred, args.gt, args.out, float(load_config(args.config).get("iou_match", 0.5)))
    print(s)


if __name__ == "__main__":
    main()
