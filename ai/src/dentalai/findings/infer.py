"""Task 3.1 inference: run the caries model on one image and write Contract 3.

Backends:
    yolo   Ultralytics weights (detect or segment). Masks are stored as COCO RLE.
    mock   reads ``<image stem>.caries.json`` next to the image ({"findings": [{bbox, score}]}).
           Used by tests and the offline demo.

Usage:
    python -m dentalai.findings.infer --image front.jpg --view front --out session/
    python -m dentalai.findings.infer --list data/splits/val.txt --images-root data/processed/images --out preds/val
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import numpy as np

from dentalai.audit.prepare_yolo import view_from_path
from dentalai.common import VIEWS, load_config, mask_to_rle, read_json, write_json


class CariesDetector:
    """Wraps the findings model and returns Contract 3 dicts."""

    def __init__(self, cfg: dict[str, Any], backend: str = "yolo") -> None:
        self.cfg = cfg
        icfg = cfg.get("infer", {})
        self.backend = backend
        self.conf = float(icfg.get("conf", 0.05))
        self.iou = float(icfg.get("iou", 0.5))
        self.imgsz = int(cfg.get("imgsz", 1024))
        self.model_name = icfg.get("model_name", "caries_v1")
        self.class_names = list(cfg.get("class_names", ["caries"]))
        self.model = None
        if backend == "yolo":
            from ultralytics import YOLO

            w = Path(icfg.get("weights", "weights/caries_v1.pt"))
            if not w.exists():
                raise FileNotFoundError(f"caries weights not found: {w}")
            self.model = YOLO(str(w))
        elif backend != "mock":
            raise ValueError(f"unknown findings backend {backend}")

    def predict(self, image_path: str | Path, view: str) -> dict[str, Any]:
        """Return {"view", "model", "findings": [{cls, score, bbox, mask_rle}]} for one image."""
        image_path = Path(image_path)
        if self.backend == "mock":
            side = image_path.with_name(f"{image_path.stem}.caries.json")
            data = read_json(side) if side.exists() else {"findings": []}
            findings = [{"cls": f.get("cls", "caries"), "score": float(f["score"]),
                         "bbox": [float(v) for v in f["bbox"]], "mask_rle": f.get("mask_rle")}
                        for f in data["findings"]]
            return {"view": view, "model": "mock", "findings": findings}

        from dentalai.common import read_image

        img = read_image(image_path)  # EXIF-corrected, same as the tooth map stage
        res = self.model.predict(img, conf=self.conf, iou=self.iou, imgsz=self.imgsz, retina_masks=True,
                                 verbose=False)[0]  # type: ignore[union-attr]
        findings = []
        boxes = res.boxes
        masks = res.masks.data.cpu().numpy() if res.masks is not None else None
        h, w = img.shape[:2]
        for i in range(len(boxes)):
            cls_id = int(boxes.cls[i])
            rle = None
            if masks is not None:
                m = masks[i]
                if m.shape != (h, w):
                    import cv2

                    m = cv2.resize(m.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST)
                rle = mask_to_rle(m > 0.5)
            findings.append({
                "cls": self.class_names[cls_id] if cls_id < len(self.class_names) else str(cls_id),
                "score": round(float(boxes.conf[i]), 4),
                "bbox": [round(float(v), 1) for v in boxes.xyxy[i].tolist()],
                "mask_rle": rle,
            })
        return {"view": view, "model": self.model_name, "findings": findings}

    def run(self, image_path: str | Path, view: str, out_dir: str | Path) -> dict[str, Any]:
        """Predict and write findings_<view>.json into ``out_dir``."""
        res = self.predict(image_path, view)
        write_json(res, Path(out_dir) / f"findings_{view}.json")
        return res


def _guess_view(name: str) -> str:
    return view_from_path(name) or "front"


def main() -> None:
    """CLI: a single image, or every image in a split list (never test.txt)."""
    ap = argparse.ArgumentParser(description="Caries inference (Task 3.1).")
    ap.add_argument("--image")
    ap.add_argument("--view", choices=VIEWS)
    ap.add_argument("--list", help="split list file (train.txt / val.txt)")
    ap.add_argument("--images-root", help="root that list paths are relative to")
    ap.add_argument("--out", required=True)
    ap.add_argument("--config", default="configs/findings.yaml")
    ap.add_argument("--backend", default="yolo", choices=["yolo", "mock"])
    args = ap.parse_args()
    det = CariesDetector(load_config(args.config), args.backend)
    if args.image:
        r = det.run(args.image, args.view or _guess_view(args.image), args.out)
        print(f"{len(r['findings'])} findings")
        return
    if not args.list:
        ap.error("give --image or --list")
    if Path(args.list).name == "test.txt":
        raise SystemExit("Refusing to run on test.txt outside dentalai.eval (repo rule 6).")
    root = Path(args.images_root or ".")
    out = Path(args.out)
    n = 0
    for rel in Path(args.list).read_text(encoding="utf-8").split():
        res = det.predict(root / rel, _guess_view(rel))
        res["image"] = rel
        write_json(res, out / (Path(rel).with_suffix(".json")))
        n += 1
    print(f"wrote {n} prediction files to {out}")


if __name__ == "__main__":
    main()
