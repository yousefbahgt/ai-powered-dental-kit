"""Task 3.1 (and the Task 0.5 baseline): train an Ultralytics YOLO11 caries model from a config.

Data layout (Ultralytics convention):
    <data_root>/images/<rel path>.jpg
    <data_root>/labels/<rel path>.txt
    <splits_dir>/train.txt and val.txt, one <rel path> per line (relative to <data_root>/images)

The script only reads train.txt and val.txt. test.txt is never touched here (repo rule 6).

Usage:
    python -m dentalai.findings.train --config configs/findings.yaml
    python -m dentalai.findings.train --config configs/findings.yaml --override imgsz=640 epochs=50 name=baseline_e1
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path
from typing import Any

import yaml

from dentalai.common import load_config, save_yaml, set_seed, write_json


def _parse_overrides(items: list[str]) -> dict[str, Any]:
    """Turn ["imgsz=640", "model=yolo11s-seg.pt"] into a dict with YAML-typed values."""
    out: dict[str, Any] = {}
    for it in items:
        k, v = it.split("=", 1)
        out[k] = yaml.safe_load(v)
    return out


def build_data_yaml(cfg: dict[str, Any], run_dir: Path) -> Path:
    """Write absolute train/val image lists and a data.yaml for Ultralytics into ``run_dir``."""
    data_root = Path(cfg["data_root"]).resolve()
    splits = Path(cfg["splits_dir"])
    img_root = data_root / "images"
    run_dir.mkdir(parents=True, exist_ok=True)
    lists = {}
    for name in ("train", "val"):  # never test
        src = splits / f"{name}.txt"
        if not src.exists():
            raise FileNotFoundError(f"{src} is missing. Run `python -m dentalai.audit.convert split` first.")
        rels = [ln.strip() for ln in src.read_text(encoding="utf-8").splitlines() if ln.strip()]
        missing = [r for r in rels if not (img_root / r).exists()]
        if missing:
            raise FileNotFoundError(f"{len(missing)} images in {src} do not exist under {img_root}, e.g. {missing[:3]}")
        dst = run_dir / f"{name}_images.txt"
        dst.write_text("\n".join(str(img_root / r) for r in rels) + "\n", encoding="utf-8")
        lists[name] = dst
    data = {"path": str(data_root), "train": str(lists["train"]), "val": str(lists["val"]),
            "names": {i: n for i, n in enumerate(cfg["class_names"])}}
    p = run_dir / "data.yaml"
    save_yaml(data, p)
    return p


def train(cfg: dict[str, Any]) -> dict[str, Any]:
    """Train and return the final validation metrics plus the best weights path."""
    from ultralytics import YOLO  # heavy import kept local

    seed = int(cfg.get("seed", 42))
    set_seed(seed)
    run_dir = Path(cfg.get("project", "runs/findings")) / cfg.get("name", "caries")
    data_yaml = build_data_yaml(cfg, run_dir / "_data")
    save_yaml(cfg, run_dir / "_data" / "config_used.yaml")

    mlflow = None
    if cfg.get("mlflow"):
        try:
            import mlflow as _mlflow

            mlflow = _mlflow
            mlflow.set_experiment(cfg.get("mlflow_experiment", "dental-ai-bag"))
            mlflow.start_run(run_name=cfg.get("name"))
            mlflow.log_params({k: v for k, v in cfg.items() if not isinstance(v, (dict, list))})
            mlflow.log_params({f"aug_{k}": v for k, v in (cfg.get("augment") or {}).items()})
        except ImportError:
            print("mlflow not installed; continuing without it")
            mlflow = None

    model = YOLO(cfg["model"])
    results = model.train(
        data=str(data_yaml), imgsz=int(cfg["imgsz"]), epochs=int(cfg["epochs"]), batch=cfg.get("batch", 8),
        patience=int(cfg.get("patience", 30)), seed=seed, deterministic=True, device=cfg.get("device"),
        project=str(Path(cfg.get("project", "runs/findings")).resolve()), name=cfg.get("name", "caries"),
        exist_ok=True, **(cfg.get("augment") or {}),
    )
    save_dir = Path(getattr(results, "save_dir", run_dir))
    best = save_dir / "weights" / "best.pt"
    metrics = {k: float(v) for k, v in (getattr(results, "results_dict", {}) or {}).items()}
    summary = {"best_weights": str(best), "save_dir": str(save_dir), "metrics_val": metrics}
    if save_dir.exists():
        shutil.copy(run_dir / "_data" / "config_used.yaml", save_dir / "config_used.yaml")
    write_json(summary, save_dir / "train_summary.json")
    if mlflow:
        mlflow.log_metrics({k.replace("(", "_").replace(")", ""): v for k, v in metrics.items()})
        mlflow.log_param("best_weights", str(best))
        mlflow.end_run()
    return summary


def main() -> None:
    """CLI entry point."""
    ap = argparse.ArgumentParser(description="Train the caries model (Task 3.1 / 0.5).")
    ap.add_argument("--config", default="configs/findings.yaml")
    ap.add_argument("--override", nargs="*", default=[], help="key=value pairs, e.g. imgsz=640 epochs=50")
    args = ap.parse_args()
    cfg = load_config(args.config)
    cfg.update(_parse_overrides(args.override))
    s = train(cfg)
    print(f"best weights: {s['best_weights']}")
    print(s["metrics_val"])


if __name__ == "__main__":
    main()
