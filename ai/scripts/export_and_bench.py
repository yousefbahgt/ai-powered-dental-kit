"""Task 7.1: export the caries model and benchmark the full pipeline on the target device.

Steps:
    1. export weights to the configured format (onnx / openvino / ncnn / engine), unless --skip-export
    2. validate original and exported model on the VAL split, compare recall, warn on a drop
    3. run the pipeline on up to N sessions with --force, collect timing.json
    4. report median and p95 per stage and per session, and peak RAM of this process

Usage:
    python scripts/export_and_bench.py --config configs/bench.yaml
    python scripts/export_and_bench.py --skip-export --toothmap-backend mock --findings-backend mock   # timing only
"""

from __future__ import annotations

import argparse
import resource
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from dentalai.common import df_to_markdown, load_config, write_json
from dentalai.pipeline import run_session


def peak_ram_mb() -> float:
    """Peak resident memory of this process in MB (Linux reports KB, macOS bytes)."""
    r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(r / 1024 / 1024 if sys.platform == "darwin" else r / 1024, 1)


def summarize_timings(timings: list[dict[str, float]]) -> pd.DataFrame:
    """Median and p95 per stage; per-view stages are also pooled (toothmap_*, findings_*)."""
    df = pd.DataFrame(timings)
    pooled = {}
    for prefix in ("toothmap", "findings"):
        cols = [c for c in df.columns if c.startswith(prefix + "_") and not c.endswith("_load")]
        if cols:
            pooled[f"{prefix} (per image)"] = df[cols].to_numpy().ravel()
    rows = []
    for c in df.columns:
        v = df[c].dropna().to_numpy()
        rows.append({"stage": c, "median_ms": round(float(np.median(v)), 1), "p95_ms": round(float(np.percentile(v, 95)), 1), "n": len(v)})
    for k, v in pooled.items():
        v = v[~np.isnan(v)]
        rows.append({"stage": k, "median_ms": round(float(np.median(v)), 1), "p95_ms": round(float(np.percentile(v, 95)), 1), "n": len(v)})
    return pd.DataFrame(rows)


def export_and_check(fcfg: dict[str, Any], bcfg: dict[str, Any], out: Path) -> dict[str, Any]:
    """Export the YOLO model and compare val recall before and after."""
    from ultralytics import YOLO

    from dentalai.findings.train import build_data_yaml

    weights = fcfg["infer"]["weights"]
    data_yaml = build_data_yaml(fcfg, out / "_data")
    orig = YOLO(weights)
    exported = orig.export(format=bcfg["format"], half=bool(bcfg.get("half")), int8=bool(bcfg.get("int8")),
                           imgsz=int(fcfg["imgsz"]), data=str(data_yaml) if bcfg.get("int8") else None)
    m0 = YOLO(weights).val(data=str(data_yaml), imgsz=int(fcfg["imgsz"]), verbose=False)
    m1 = YOLO(exported, task=fcfg.get("task", "detect")).val(data=str(data_yaml), imgsz=int(fcfg["imgsz"]), verbose=False)
    r0, r1 = float(m0.box.mr), float(m1.box.mr)
    drop = r0 - r1
    res = {"exported": str(exported), "recall_pytorch": round(r0, 4), "recall_exported": round(r1, 4),
           "map50_pytorch": round(float(m0.box.map50), 4), "map50_exported": round(float(m1.box.map50), 4),
           "recall_drop": round(drop, 4), "ok": drop <= float(bcfg.get("max_recall_drop", 0.02))}
    if not res["ok"]:
        print(f"WARNING: recall dropped by {drop:.3f} after export ({bcfg['format']}, half={bcfg.get('half')}, "
              f"int8={bcfg.get('int8')}). Do not deploy this build.")
    return res


def main() -> None:
    """CLI entry point."""
    ap = argparse.ArgumentParser(description="Export + benchmark (Task 7.1).")
    ap.add_argument("--config", default="configs/bench.yaml")
    ap.add_argument("--pipeline-config", default="configs/pipeline.yaml")
    ap.add_argument("--out", default="outputs/bench")
    ap.add_argument("--skip-export", action="store_true")
    ap.add_argument("--toothmap-backend", choices=["segmentanytooth", "mock"])
    ap.add_argument("--findings-backend", choices=["yolo", "mock"])
    args = ap.parse_args()
    bcfg, pcfg = load_config(args.config), load_config(args.pipeline_config)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    result: dict[str, Any] = {"device": bcfg.get("format")}
    if not args.skip_export:
        result["export"] = export_and_check(load_config(pcfg["findings_config"]), bcfg, out)
    sessions = sorted(p.parent for p in Path(bcfg["sessions_dir"]).rglob("session.json"))[: int(bcfg.get("max_sessions", 20))]
    if not sessions:
        raise SystemExit(f"no sessions under {bcfg['sessions_dir']}")
    timings = [run_session(s, pcfg, force=True, toothmap_backend=args.toothmap_backend,
                           findings_backend=args.findings_backend)["timing"] for s in sessions]
    table = summarize_timings(timings)
    table.to_csv(out / "timing_summary.csv", index=False)
    result.update({"sessions": len(sessions), "peak_ram_mb": peak_ram_mb(),
                   "session_total_median_ms": float(table.set_index("stage").loc["total_ms", "median_ms"]),
                   "session_total_p95_ms": float(table.set_index("stage").loc["total_ms", "p95_ms"])})
    write_json(result, out / "bench.json")
    md = ["# Benchmark\n", f"Sessions: {len(sessions)}. Peak RAM: {result['peak_ram_mb']} MB.\n", df_to_markdown(table)]
    if "export" in result:
        md += ["\n## Export check\n", "| Key | Value |", "| --- | --- |"] + [f"| {k} | {v} |" for k, v in result["export"].items()]
    (out / "bench.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(df_to_markdown(table))
    print({k: v for k, v in result.items() if k != "export"})


if __name__ == "__main__":
    main()
