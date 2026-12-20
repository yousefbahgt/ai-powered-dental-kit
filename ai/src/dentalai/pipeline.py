"""Task 4.3: run every stage on one capture session.

A session folder holds session.json (Contract 1) and the five photos. Stages, in order:
    quality -> tooth map -> caries -> fusion -> report
Each stage writes its outputs into the session folder and is skipped when they already exist,
unless --force is given. Stage times in milliseconds go to timing.json (used by Task 7.1).

Usage:
    python -m dentalai.pipeline --session data/sessions/S0001
    python -m dentalai.pipeline --session data/sessions/S0001 --force --findings-backend mock --toothmap-backend mock
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from dentalai.common import VIEWS, load_config, read_image, read_json, timer, write_json


def _session_images(d: Path) -> dict[str, Path]:
    """Map view -> image path from session.json, falling back to <view>.jpg files."""
    out: dict[str, Path] = {}
    if (d / "session.json").exists():
        for im in read_json(d / "session.json").get("images", []):
            p = Path(im["path"])
            if not p.is_absolute():
                p = d / p if (d / p).exists() else d / p.name
            out[im["view"]] = p
    for v in VIEWS:
        if v not in out:
            for ext in (".jpg", ".jpeg", ".png"):
                if (d / f"{v}{ext}").exists():
                    out[v] = d / f"{v}{ext}"
                    break
    return out


def run_session(session_dir: str | Path, cfg: dict[str, Any], force: bool = False,
                toothmap_backend: str | None = None, findings_backend: str | None = None) -> dict[str, Any]:
    """Run the full pipeline. Returns {"chart", "timing", "quality"}."""
    from dentalai.capture.quality import check
    from dentalai.findings.infer import CariesDetector
    from dentalai.fusion.fuse import fuse_dir
    from dentalai.report.render import render_session
    from dentalai.toothmap.infer import ToothMapper

    d = Path(session_dir)
    images = _session_images(d)
    if not images:
        raise FileNotFoundError(f"no images found in {d}")
    timing: dict[str, float] = {}
    thr = load_config(cfg["thresholds"])

    # 1. quality ----------------------------------------------------------
    qcfg = load_config(cfg["quality_config"])
    qpath = d / "quality.json"
    if force or not qpath.exists():
        with timer(timing, "quality"):
            quality = {v: check(read_image(p), qcfg) for v, p in images.items()}
        write_json(quality, qpath)
    else:
        quality = read_json(qpath)
    run_views = [v for v in images if quality.get(v, {}).get("passed", True) or not cfg.get("skip_failed_quality")]

    # 2. tooth map --------------------------------------------------------
    tcfg = load_config(cfg["toothmap_config"])
    if toothmap_backend:
        tcfg["backend"] = toothmap_backend
    todo = [v for v in run_views if force or not (d / f"toothmap_{v}.png").exists()]
    if todo:
        with timer(timing, "toothmap_load"):
            mapper = ToothMapper(tcfg)
        for v in todo:
            with timer(timing, f"toothmap_{v}"):
                mapper.run(images[v], v, d)

    # 3. caries -----------------------------------------------------------
    fcfg = load_config(cfg["findings_config"])
    backend = findings_backend or cfg.get("findings_backend", "yolo")
    todo = [v for v in run_views if force or not (d / f"findings_{v}.json").exists()]
    if todo:
        with timer(timing, "findings_load"):
            det = CariesDetector(fcfg, backend)
        for v in todo:
            with timer(timing, f"findings_{v}"):
                det.run(images[v], v, d)

    # 4. fusion (cheap, always rerun so threshold changes apply) ---------
    with timer(timing, "fusion"):
        chart = fuse_dir(d, load_config(cfg["fusion_config"]), thr)

    # 5. report -----------------------------------------------------------
    with timer(timing, "report"):
        render_session(d, load_config(cfg["report_config"]), thr)

    timing["total_ms"] = round(sum(v for k, v in timing.items() if k != "total_ms"), 2)
    write_json(timing, d / "timing.json")
    return {"chart": chart, "timing": timing, "quality": quality}


def main() -> None:
    """CLI entry point."""
    ap = argparse.ArgumentParser(description="Run the full pipeline on a session folder (Task 4.3).")
    ap.add_argument("--session", required=True)
    ap.add_argument("--config", default="configs/pipeline.yaml")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--toothmap-backend", choices=["segmentanytooth", "mock"])
    ap.add_argument("--findings-backend", choices=["yolo", "mock"])
    args = ap.parse_args()
    r = run_session(args.session, load_config(args.config), args.force, args.toothmap_backend, args.findings_backend)
    print("summary:", r["chart"]["summary"])
    print("timing ms:", r["timing"])
    failed = {v: q["reasons"] for v, q in r["quality"].items() if not q["passed"]}
    if failed:
        print("quality warnings:", failed)


if __name__ == "__main__":
    main()
