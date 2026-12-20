"""Task 4.1: link caries findings to teeth and aggregate them across the five views.

Step 1, inside each view:
    1. turn the finding into a binary mask (its RLE mask, or the box when the model is a detector)
    2. intersect with the FDI tooth map and count pixels per tooth
    3. overlap ratio = tooth pixels / finding area
    4. assign the finding to the tooth with the highest ratio if it is >= min_overlap
    5. also assign a second tooth if its ratio is >= second_tooth_overlap (lesion between two teeth)
    6. otherwise log the finding as unassigned (many of these point at a tooth map problem)

Step 2, per tooth across views:
    suspicious   at least one finding assigned in any view
    no_finding   visible (area >= min_visible_area_px) in at least one view, no finding
    not_visible  everything else. A tooth nobody saw is never reported as healthy.

Usage:
    python -m dentalai.fusion.fuse --session path/to/session
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from dentalai.common import (
    DISCLAIMER_EN,
    FDI_ALL,
    STATUS_NO_FINDING,
    STATUS_NOT_VISIBLE,
    STATUS_SUSPICIOUS,
    VIEWS,
    bbox_to_mask,
    load_config,
    read_json,
    rle_to_mask,
    write_json,
)


def score_level(score: float, thr: dict[str, float]) -> str:
    """Map a score to low / medium / high using thresholds.yaml."""
    if score >= float(thr["t_high"]):
        return "high"
    if score >= float(thr["t_med"]):
        return "medium"
    return "low"


def assign_finding(finding: dict[str, Any], toothmap: np.ndarray, cfg: dict[str, Any]) -> tuple[list[int], dict[int, float]]:
    """Return (assigned FDI list, ratio per FDI) for one finding on one tooth map."""
    shape = toothmap.shape[:2]
    if finding.get("mask_rle"):
        m = rle_to_mask(finding["mask_rle"])
        if m.shape != shape:
            m = cv2.resize(m.astype(np.uint8), (shape[1], shape[0]), interpolation=cv2.INTER_NEAREST).astype(bool)
    else:
        m = bbox_to_mask(finding["bbox"], shape)
    area = int(m.sum())
    if area == 0:
        return [], {}
    vals, counts = np.unique(toothmap[m], return_counts=True)
    ratios = {int(v): round(float(c) / area, 4) for v, c in zip(vals, counts, strict=False) if v != 0}
    if not ratios:
        return [], ratios
    ranked = sorted(ratios.items(), key=lambda kv: -kv[1])
    assigned: list[int] = []
    if ranked[0][1] >= float(cfg.get("min_overlap", 0.3)):
        assigned.append(ranked[0][0])
        if len(ranked) > 1 and ranked[1][1] >= float(cfg.get("second_tooth_overlap", 0.35)):
            assigned.append(ranked[1][0])
    return assigned, ratios


def fuse_session(views: dict[str, dict[str, Any]], cfg: dict[str, Any], thr: dict[str, float],
                 session_id: str = "") -> tuple[dict[str, Any], dict[str, Any]]:
    """Fuse in-memory inputs.

    ``views`` maps view name -> {"toothmap": np.ndarray, "findings": Contract 3 dict}.
    Returns (chart Contract 4, fusion log).
    """
    min_vis = int(cfg.get("min_visible_area_px", 800))
    t_low = float(thr["t_low"])
    seen: dict[int, list[str]] = {}
    hits: dict[int, list[dict[str, Any]]] = {}
    log: dict[str, Any] = {"session_id": session_id, "assigned": [], "unassigned": [], "below_t_low": 0}
    for view, data in views.items():
        tmap = data["toothmap"]
        vals, counts = np.unique(tmap, return_counts=True)
        for v, c in zip(vals, counts, strict=False):
            if v != 0 and c >= min_vis:
                seen.setdefault(int(v), []).append(view)
        for k, f in enumerate(data["findings"].get("findings", [])):
            if float(f["score"]) < t_low:
                log["below_t_low"] += 1
                continue
            assigned, ratios = assign_finding(f, tmap, cfg)
            entry = {"view": view, "index": k, "score": float(f["score"]), "bbox": f["bbox"],
                     "ratios": {str(a): b for a, b in ratios.items()}}
            if assigned:
                log["assigned"].append({**entry, "teeth": assigned})
                for t in assigned:
                    hits.setdefault(t, []).append({"view": view, "score": float(f["score"])})
            else:
                log["unassigned"].append(entry)

    teeth: dict[str, Any] = {}
    for fdi in FDI_ALL:
        if fdi in hits:
            best = max(h["score"] for h in hits[fdi])
            teeth[str(fdi)] = {
                "status": STATUS_SUSPICIOUS,
                "level": score_level(best, thr),
                "max_score": round(best, 4),
                "views": sorted({h["view"] for h in hits[fdi]}, key=VIEWS.index),
                "seen_in": sorted(seen.get(fdi, []), key=VIEWS.index),
            }
        elif fdi in seen:
            teeth[str(fdi)] = {"status": STATUS_NO_FINDING, "seen_in": sorted(seen[fdi], key=VIEWS.index)}
        else:
            teeth[str(fdi)] = {"status": STATUS_NOT_VISIBLE}
    counts = {s: sum(1 for t in teeth.values() if t["status"] == s)
              for s in (STATUS_SUSPICIOUS, STATUS_NO_FINDING, STATUS_NOT_VISIBLE)}
    chart = {"session_id": session_id, "teeth": teeth, "summary": counts, "views_used": list(views),
             "thresholds": {k: thr[k] for k in ("t_low", "t_med", "t_high")}, "disclaimer": DISCLAIMER_EN}
    log["unassigned_count"] = len(log["unassigned"])
    return chart, log


def fuse_dir(session_dir: str | Path, cfg: dict[str, Any], thr: dict[str, float]) -> dict[str, Any]:
    """Read toothmap_<view>.png + findings_<view>.json from a session folder, write chart.json and fusion_log.json."""
    d = Path(session_dir)
    sid = read_json(d / "session.json").get("session_id", d.name) if (d / "session.json").exists() else d.name
    views = {}
    for v in VIEWS:
        tm, fj = d / f"toothmap_{v}.png", d / f"findings_{v}.json"
        if tm.exists() and fj.exists():
            views[v] = {"toothmap": cv2.imread(str(tm), cv2.IMREAD_UNCHANGED), "findings": read_json(fj)}
    if not views:
        raise FileNotFoundError(f"no toothmap/findings pairs in {d}")
    chart, log = fuse_session(views, cfg, thr, sid)
    write_json(chart, d / "chart.json")
    write_json(log, d / "fusion_log.json")
    return chart


def main() -> None:
    """CLI entry point."""
    ap = argparse.ArgumentParser(description="Fuse findings with tooth maps (Task 4.1).")
    ap.add_argument("--session", required=True)
    ap.add_argument("--config", default="configs/fusion.yaml")
    ap.add_argument("--thresholds", default="configs/thresholds.yaml")
    args = ap.parse_args()
    chart = fuse_dir(args.session, load_config(args.config), load_config(args.thresholds))
    print(chart["summary"])


if __name__ == "__main__":
    main()
