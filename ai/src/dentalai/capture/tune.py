"""Task 5.1: tune the quality thresholds from two folders of hand-sorted photos (good/ and bad/).

Bad photos fail for different reasons (blur, dark, glare), so a single ROC cut per metric would let
one failure type drag the threshold around. Each rule is set instead so that ``keep_good`` of the
good photos pass it (default 95%). The report shows, per rule, how many bad photos it rejects and
the ROC AUC of the metric, so weak metrics are visible.

Usage:
    python -m dentalai.capture.tune --good data/quality/good --bad data/quality/bad --write configs/quality.yaml
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from dentalai.capture.quality import check, metrics
from dentalai.common import list_images, load_config, read_image, save_yaml, write_json

RULES = [  # (config key, metric, direction) ; "min" means the metric must be >= threshold
    ("min_blur", "blur", "min"),
    ("min_brightness", "brightness", "min"),
    ("max_brightness", "brightness", "max"),
    ("max_overexposed", "overexposed", "max"),
]


def _auc(good: np.ndarray, bad: np.ndarray, higher_is_good: bool) -> float:
    """ROC AUC via the Mann-Whitney statistic."""
    if not len(good) or not len(bad):
        return float("nan")
    g, b = (good, bad) if higher_is_good else (-good, -bad)
    wins = (g[:, None] > b[None, :]).sum() + 0.5 * (g[:, None] == b[None, :]).sum()
    return float(wins / (len(g) * len(b)))


def tune(good_dir: str | Path, bad_dir: str | Path, base_cfg: dict[str, Any], keep_good: float = 0.95) -> tuple[dict[str, Any], pd.DataFrame]:
    """Return (new config, per-rule report)."""
    rows = []
    for label, d in (("good", good_dir), ("bad", bad_dir)):
        for p in list_images(d):
            rows.append({"label": label, "file": p.name, **metrics(read_image(p))})
    df = pd.DataFrame(rows)
    if df.empty or not (df.label == "good").any():
        raise ValueError("need at least one image in the good folder")
    g, b = df[df.label == "good"], df[df.label == "bad"]
    cfg = dict(base_cfg)
    report = []
    for key, met, direction in RULES:
        gv = g[met].to_numpy(float)
        thr = float(np.quantile(gv, 1 - keep_good)) if direction == "min" else float(np.quantile(gv, keep_good))
        cfg[key] = round(thr, 5)
        bv = b[met].to_numpy(float)
        rejected = int((bv < thr).sum()) if direction == "min" else int((bv > thr).sum())
        report.append({"rule": key, "threshold": round(thr, 5), "good_pass_rate": keep_good,
                       "bad_rejected": rejected, "bad_total": len(bv),
                       "auc": round(_auc(gv, bv, direction == "min"), 3)})
    rep = pd.DataFrame(report)
    # overall effect of the tuned gate
    df["passed"] = [check(read_image(Path(good_dir if r.label == "good" else bad_dir) / r.file), cfg)["passed"]
                    for r in df.itertuples()]
    cfg["_tuned"] = {"good_pass": round(float(df[df.label == "good"].passed.mean()), 3),
                     "bad_reject": round(float(1 - df[df.label == "bad"].passed.mean()), 3) if len(b) else None,
                     "n_good": int(len(g)), "n_bad": int(len(b))}
    return cfg, rep


def main() -> None:
    """CLI entry point."""
    ap = argparse.ArgumentParser(description="Tune quality thresholds (Task 5.1).")
    ap.add_argument("--good", required=True)
    ap.add_argument("--bad", required=True)
    ap.add_argument("--config", default="configs/quality.yaml")
    ap.add_argument("--write", default=None, help="write the tuned config here (default: print only)")
    ap.add_argument("--keep-good", type=float, default=0.95)
    ap.add_argument("--report", default="outputs/quality_tuning.csv")
    args = ap.parse_args()
    cfg, rep = tune(args.good, args.bad, load_config(args.config), args.keep_good)
    Path(args.report).parent.mkdir(parents=True, exist_ok=True)
    rep.to_csv(args.report, index=False)
    print(rep.to_string(index=False))
    print(cfg["_tuned"])
    if args.write:
        save_yaml(cfg, args.write)
        print(f"written to {args.write}")
    else:
        write_json(cfg, Path(args.report).with_suffix(".json"))


if __name__ == "__main__":
    main()
