"""Tests for Task 6.1, 6.2 and the timing part of 7.1."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from dentalai.common import load_config, write_json
from dentalai.eval.eval_e2e import _metrics, evaluate
from dentalai.eval.error_analysis import run as run_errors
from dentalai.pipeline import run_session
from dentalai.synth import write_demo_session

ROOT = Path(__file__).resolve().parents[1]


def _chart(sid: str, statuses: dict[int, str]) -> dict:
    return {"session_id": sid, "teeth": {str(k): {"status": v, **({"level": "high", "max_score": 0.9} if v == "suspicious" else {})}
                                         for k, v in statuses.items()}}


def test_metrics_and_definitions(tmp_path: Path) -> None:
    s = tmp_path / "sessions"
    write_json(_chart("A", {11: "suspicious", 12: "no_finding", 13: "not_visible", 14: "suspicious"}), s / "A" / "chart.json")
    write_json(_chart("B", {11: "no_finding", 12: "suspicious"}), s / "B" / "chart.json")
    gt = pd.DataFrame([
        ("A", 11, "caries"), ("A", 12, "no_caries"), ("A", 13, "caries"), ("A", 14, "no_caries"), ("A", 15, "unclear"),
        ("B", 11, "caries"), ("B", 12, "no_caries"),
    ], columns=["session_id", "fdi", "gt"])
    gt.to_csv(tmp_path / "gt.csv", index=False)
    r = evaluate(s, tmp_path / "gt.csv", tmp_path / "o", {"n_bootstrap": 200, "seed": 1})
    o = r["overall"]
    assert (o["tp"], o["fn"], o["tn"], o["fp"]) == (1, 2, 1, 2)  # A13 not visible -> FN
    assert r["teeth_unclear_dropped"] == 1
    assert r["visible_only"]["fn"] == 1
    assert r["caries_teeth_not_visible"] == 1
    assert (tmp_path / "o" / "e2e_report.md").exists() and (tmp_path / "o" / "confusion_matrix.png").exists()
    evaluate(s, tmp_path / "gt.csv", tmp_path / "o", {"n_bootstrap": 50})
    assert len((tmp_path / "o" / "TEST_RUNS.log").read_text().splitlines()) == 2


def test_metrics_helper() -> None:
    m = _metrics(np.array([1, 1, 0, 0]), np.array([1, 0, 0, 1]))
    assert m["sensitivity"] == 0.5 and m["specificity"] == 0.5


def test_error_analysis_on_demo(tmp_path: Path) -> None:
    sessions = tmp_path / "sessions"
    gt = write_demo_session(sessions / "S1", "S1", "P1", seed=5, caries_teeth={16, 21})
    cfg = load_config(ROOT / "configs" / "pipeline.yaml")
    cfg = {k: str(ROOT / v) if isinstance(v, str) and v.startswith("configs/") else v for k, v in cfg.items()}
    run_session(sessions / "S1", cfg, toothmap_backend="mock", findings_backend="mock")
    rows = [{"session_id": "S1", "fdi": k, "gt": v} for k, v in gt.items()]
    rows[0]["gt"] = "caries" if rows[0]["gt"] == "no_caries" else "no_caries"  # inject one error
    rows.append({"session_id": "S1", "fdi": 18, "gt": "caries"})  # never visible -> FN
    pd.DataFrame(rows).to_csv(tmp_path / "gt.csv", index=False)
    evaluate(sessions, tmp_path / "gt.csv", tmp_path / "e2e", {"n_bootstrap": 50})
    errs = run_errors(tmp_path / "e2e" / "e2e_teeth.csv", sessions, tmp_path / "err")
    assert len(errs) == 2
    assert (errs[errs.fdi == 18].cause == "not_visible").all()
    assert any((tmp_path / "err").glob("*.png"))


def test_bench_summary() -> None:
    sys.path.insert(0, str(ROOT / "scripts"))
    from export_and_bench import summarize_timings

    t = summarize_timings([{"toothmap_front": 10, "toothmap_left": 20, "fusion": 5, "total_ms": 35},
                           {"toothmap_front": 12, "toothmap_left": 18, "fusion": 6, "total_ms": 36}])
    s = t.set_index("stage")
    assert s.loc["toothmap (per image)", "n"] == 4
    assert s.loc["total_ms", "median_ms"] == 35.5
