"""Task 6.1: end-to-end tooth-level evaluation of chart.json files against dentist ground truth.

Ground truth CSV columns: session_id, fdi, gt (caries | no_caries | unclear), optional patient_id.
Teeth marked unclear are dropped and counted.

Definitions (written into the report so nobody has to guess):
    positive prediction   status == suspicious
    negative prediction   no_finding or not_visible
A carious tooth the system never saw counts as a miss in the primary numbers, because the system
did not flag it. Coverage and "visible only" numbers are reported next to them.

Confidence intervals: percentile bootstrap over PATIENTS (teeth of one patient are not independent).

The test set is meant to be opened once. Each run appends to TEST_RUNS.log in the output folder
and prints a warning when the folder already holds an earlier run.

Usage:
    python -m dentalai.eval.eval_e2e --sessions data/test_sessions --gt data/test_gt.csv --out outputs/e2e
"""

from __future__ import annotations

import argparse
import datetime as dt
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from dentalai.common import df_to_markdown, load_config, read_json, tooth_type, write_json


def load_predictions(sessions_root: str | Path) -> pd.DataFrame:
    """One row per (session, tooth) from every chart.json under ``sessions_root``."""
    rows = []
    for cj in sorted(Path(sessions_root).rglob("chart.json")):
        chart = read_json(cj)
        sid = chart.get("session_id") or cj.parent.name
        for fdi, t in chart["teeth"].items():
            rows.append({"session_id": str(sid), "fdi": int(fdi), "status": t["status"],
                         "level": t.get("level"), "max_score": t.get("max_score")})
    return pd.DataFrame(rows)


def _metrics(y: np.ndarray, p: np.ndarray) -> dict[str, float]:
    tp, fn = int(((y == 1) & (p == 1)).sum()), int(((y == 1) & (p == 0)).sum())
    tn, fp = int(((y == 0) & (p == 0)).sum()), int(((y == 0) & (p == 1)).sum())
    div = lambda a, b: a / b if b else float("nan")  # noqa: E731
    return {"tp": tp, "fn": fn, "tn": tn, "fp": fp, "sensitivity": div(tp, tp + fn), "specificity": div(tn, tn + fp),
            "ppv": div(tp, tp + fp), "npv": div(tn, tn + fn)}


def bootstrap_ci(df: pd.DataFrame, n: int, seed: int, ci: float) -> dict[str, tuple[float, float]]:
    """Percentile CI for sensitivity, specificity, PPV, NPV, resampling patients with replacement."""
    rng = np.random.default_rng(seed)
    groups = {pid: g for pid, g in df.groupby("patient_id")}
    pids = list(groups)
    keys = ("sensitivity", "specificity", "ppv", "npv")
    samples: dict[str, list[float]] = {k: [] for k in keys}
    for _ in range(n):
        pick = rng.choice(pids, size=len(pids), replace=True)
        sub = pd.concat([groups[p] for p in pick])
        m = _metrics(sub.y.to_numpy(), sub.p.to_numpy())
        for k in keys:
            if not np.isnan(m[k]):
                samples[k].append(m[k])
    lo, hi = (1 - ci) / 2 * 100, (1 + ci) / 2 * 100
    return {k: (round(float(np.percentile(v, lo)), 4), round(float(np.percentile(v, hi)), 4)) if v else (float("nan"), float("nan"))
            for k, v in samples.items()}


def _fmt(m: dict[str, Any], ci: dict[str, tuple[float, float]] | None, k: str) -> str:
    v = m[k]
    if np.isnan(v):
        return "n/a"
    return f"{v:.3f}" + (f" [{ci[k][0]:.3f}, {ci[k][1]:.3f}]" if ci and k in ci else "")


def evaluate(sessions_root: str | Path, gt_csv: str | Path, out_dir: str | Path, cfg: dict[str, Any]) -> dict[str, Any]:
    """Run the evaluation and write e2e_report.md, e2e_metrics.json, confusion_matrix.png and per-tooth CSV."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    log = out / "TEST_RUNS.log"
    previous = log.read_text(encoding="utf-8").strip().splitlines() if log.exists() else []
    if previous:
        print(f"WARNING: this output folder already holds {len(previous)} earlier test run(s). "
              "If anything changed after seeing those numbers, the test result is no longer clean.")
    with open(log, "a", encoding="utf-8") as f:
        f.write(f"{dt.datetime.now().isoformat(timespec='seconds')} sessions={sessions_root} gt={gt_csv}\n")

    gt = pd.read_csv(gt_csv)
    gt["session_id"] = gt.session_id.astype(str)
    gt["fdi"] = gt.fdi.astype(int)
    if "patient_id" not in gt.columns:
        gt["patient_id"] = gt.session_id
    pred = load_predictions(sessions_root)
    df = gt.merge(pred, on=["session_id", "fdi"], how="left")
    missing_sessions = sorted(set(df[df.status.isna()].session_id))
    df["status"] = df.status.fillna("not_visible")
    n_unclear = int((df["gt"] == "unclear").sum())
    df = df[df["gt"].isin(["caries", "no_caries"])].copy()
    df["y"] = (df["gt"] == "caries").astype(int)
    df["p"] = (df.status == "suspicious").astype(int)
    df["visible"] = df.status != "not_visible"
    df["tooth_type"] = df.fdi.map(tooth_type)
    df.to_csv(out / "e2e_teeth.csv", index=False)

    n_boot, seed, ci_lvl = int(cfg.get("n_bootstrap", 2000)), int(cfg.get("seed", 42)), float(cfg.get("ci", 0.95))
    overall = _metrics(df.y.to_numpy(), df.p.to_numpy())
    overall_ci = bootstrap_ci(df, n_boot, seed, ci_lvl)
    vis = df[df.visible]
    visible = _metrics(vis.y.to_numpy(), vis.p.to_numpy())
    visible_ci = bootstrap_ci(vis, n_boot, seed, ci_lvl) if len(vis) else None
    by_type = []
    for tt, g in df.groupby("tooth_type"):
        m = _metrics(g.y.to_numpy(), g.p.to_numpy())
        c = bootstrap_ci(g, n_boot, seed, ci_lvl)
        by_type.append({"tooth_type": tt, "teeth": len(g), "caries": int(g.y.sum()),
                        "sensitivity": _fmt(m, c, "sensitivity"), "specificity": _fmt(m, c, "specificity")})
    pat = df.groupby("patient_id").agg(y=("y", "max"), p=("p", "max"))
    patient = _metrics(pat.y.to_numpy(), pat.p.to_numpy())
    coverage = float(df.visible.mean()) if len(df) else float("nan")
    caries_not_seen = int(((df.y == 1) & ~df.visible).sum())

    # confusion matrix
    fig, ax = plt.subplots(figsize=(3.6, 3.2))
    cm = np.array([[overall["tn"], overall["fp"]], [overall["fn"], overall["tp"]]])
    ax.imshow(cm, cmap="Blues")
    for (i, j), v in np.ndenumerate(cm):
        ax.text(j, i, str(v), ha="center", va="center", color="black", fontsize=12)
    ax.set_xticks([0, 1], ["pred: not flagged", "pred: suspicious"], fontsize=8)
    ax.set_yticks([0, 1], ["GT: no caries", "GT: caries"], fontsize=8)
    ax.set_title("Tooth level", fontsize=10)
    fig.tight_layout()
    fig.savefig(out / "confusion_matrix.png", dpi=140)
    plt.close(fig)

    res = {
        "teeth_evaluated": int(len(df)), "teeth_unclear_dropped": n_unclear, "patients": int(df.patient_id.nunique()),
        "sessions_missing_chart": missing_sessions, "overall": overall, "overall_ci": overall_ci,
        "visible_only": visible, "visible_only_ci": visible_ci, "patient_level": patient,
        "coverage_visible": round(coverage, 4), "caries_teeth_not_visible": caries_not_seen,
        "bootstrap": {"n": n_boot, "ci": ci_lvl, "unit": "patient"},
    }
    write_json(res, out / "e2e_metrics.json")
    L = ["# End-to-end evaluation (test set)\n",
         f"{len(df)} teeth from {res['patients']} patients; {n_unclear} teeth marked unclear were dropped. "
         f"{ci_lvl:.0%} CIs from {n_boot} bootstrap resamples of patients.\n",
         "Positive = suspicious. A carious tooth that was not visible in any view counts as missed.\n",
         "| Scope | Sensitivity | Specificity | PPV | NPV | TP | FN | TN | FP |", "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for name, m, c in (("All teeth", overall, overall_ci), ("Visible teeth only", visible, visible_ci),
                       ("Patient level", patient, None)):
        L.append(f"| {name} | {_fmt(m, c, 'sensitivity')} | {_fmt(m, c, 'specificity')} | {_fmt(m, c, 'ppv')} | "
                 f"{_fmt(m, c, 'npv')} | {m['tp']} | {m['fn']} | {m['tn']} | {m['fp']} |")
    L += [f"\nCoverage: {coverage:.1%} of evaluated teeth were visible in at least one view. "
          f"{caries_not_seen} carious teeth were never visible.\n", "## By tooth type\n", df_to_markdown(pd.DataFrame(by_type)),
          "\n![confusion](confusion_matrix.png)\n",
          "## What this does not show\n",
          "- Interproximal and subsurface caries are outside the scope of photo screening.",
          "- One site and one camera: generalisation to other settings is not tested."]
    if missing_sessions:
        L.append(f"\nSessions in GT without chart.json (counted as not visible): {missing_sessions}")
    (out / "e2e_report.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    return res


def main() -> None:
    """CLI entry point."""
    ap = argparse.ArgumentParser(description="End-to-end tooth-level evaluation (Task 6.1).")
    ap.add_argument("--sessions", required=True)
    ap.add_argument("--gt", required=True)
    ap.add_argument("--out", default="outputs/e2e")
    ap.add_argument("--config", default="configs/e2e.yaml")
    args = ap.parse_args()
    r = evaluate(args.sessions, args.gt, args.out, load_config(args.config))
    print({k: r[k] for k in ("teeth_evaluated", "coverage_visible")}, r["overall"])


if __name__ == "__main__":
    main()
