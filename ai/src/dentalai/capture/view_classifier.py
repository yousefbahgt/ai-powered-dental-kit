"""Task 5.3 (optional): view classifier to catch photos taken from the wrong angle.

Only worth building if field tests show people capture the wrong view. The labels are free: the
guided capture already knows which view each saved photo belongs to.

    prepare  copy session photos into <out>/{train,val}/<view>/ (split by session, seed fixed)
    train    YOLO11n-cls on that folder
    check    compare the predicted view with the expected one

Usage:
    python -m dentalai.capture.view_classifier prepare --sessions data/sessions --out data/views
    python -m dentalai.capture.view_classifier train --data data/views --epochs 30
"""

from __future__ import annotations

import argparse
import random
import shutil
from pathlib import Path
from typing import Any

from dentalai.common import VIEWS, read_json


def prepare(sessions: str | Path, out: str | Path, val_frac: float = 0.2, seed: int = 42) -> dict[str, int]:
    """Build an image-classification folder from session.json files, split by session."""
    dirs = sorted(p.parent for p in Path(sessions).rglob("session.json"))
    random.Random(seed).shuffle(dirs)
    n_val = max(1, int(len(dirs) * val_frac)) if len(dirs) > 1 else 0
    counts = {"train": 0, "val": 0}
    for i, d in enumerate(dirs):
        split = "val" if i < n_val else "train"
        for im in read_json(d / "session.json").get("images", []):
            src = d / im["path"]
            if src.exists() and im["view"] in VIEWS:
                dst = Path(out) / split / im["view"] / f"{d.name}_{src.name}"
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(src, dst)
                counts[split] += 1
    return counts


def train(data: str | Path, epochs: int = 30, imgsz: int = 224, model: str = "yolo11n-cls.pt") -> Any:
    """Train the classifier with Ultralytics."""
    from ultralytics import YOLO

    return YOLO(model).train(data=str(data), epochs=epochs, imgsz=imgsz, seed=42, deterministic=True)


def check_view(weights: str | Path, image_path: str | Path, expected: str, min_conf: float = 0.7) -> dict[str, Any]:
    """Return {"ok", "predicted", "confidence"}; ok is False when unsure or when the view differs."""
    from ultralytics import YOLO

    r = YOLO(str(weights)).predict(str(image_path), verbose=False)[0]
    top = int(r.probs.top1)
    pred, conf = r.names[top], float(r.probs.top1conf)
    return {"ok": pred == expected and conf >= min_conf, "predicted": pred, "confidence": round(conf, 3)}


def main() -> None:
    """CLI entry point."""
    ap = argparse.ArgumentParser(description="Optional view classifier (Task 5.3).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--sessions", required=True)
    p.add_argument("--out", required=True)
    t = sub.add_parser("train")
    t.add_argument("--data", required=True)
    t.add_argument("--epochs", type=int, default=30)
    c = sub.add_parser("check")
    c.add_argument("--weights", required=True)
    c.add_argument("--image", required=True)
    c.add_argument("--expected", required=True, choices=VIEWS)
    args = ap.parse_args()
    if args.cmd == "prepare":
        print(prepare(args.sessions, args.out))
    elif args.cmd == "train":
        train(args.data, args.epochs)
    else:
        print(check_view(args.weights, args.image, args.expected))


if __name__ == "__main__":
    main()
