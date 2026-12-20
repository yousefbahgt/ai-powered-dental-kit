"""Task 2.1: SegmentAnyTooth wrapper that writes Contract 2 (tooth map png + json).

Backends:
    yolo             our YOLO-seg model trained on IOP-Compass (classes are FDI numbers as strings).
    segmentanytooth  the real model. Needs a clone of github.com/thangngoc89/segmentanytooth in
                     ``repo_dir`` and the licensed weights in ``weight_dir``.
    mock             reads ``<image stem>.toothmap.png`` next to the image. Used by tests and the
                     offline demo; it lets the rest of the pipeline run before the weights arrive.

Usage:
    python -m dentalai.toothmap.infer --image session/front.jpg --view front --out session/
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from dentalai.common import EXPECTED_QUADRANTS, VIEWS, load_config, write_json


class ToothMapper:
    """Load the tooth segmentation model once and run it per image."""

    def __init__(self, cfg: dict[str, Any]) -> None:
        self.cfg = cfg
        self.backend = cfg.get("backend", "segmentanytooth")
        self.min_area = int(cfg.get("min_area_px", 400))
        self._predict = None
        if self.backend == "segmentanytooth":
            repo = Path(cfg.get("repo_dir", "third_party/segmentanytooth")).resolve()
            if repo.exists() and str(repo) not in sys.path:
                sys.path.insert(0, str(repo))
            try:
                from segmentanytooth import predict  # type: ignore[import-not-found]
            except ImportError as exc:
                raise ImportError(
                    "SegmentAnyTooth is not importable. Clone github.com/thangngoc89/segmentanytooth into "
                    f"{repo} and install its requirements, or set backend: mock for offline tests."
                ) from exc
            self._predict = predict
            self.weight_dir = str(Path(cfg.get("weight_dir", "weights/segmentanytooth")).resolve())
            self.sam_batch_size = int(cfg.get("sam_batch_size", 8))
        elif self.backend == "yolo":
            from ultralytics import YOLO  # our own YOLO-seg model trained on IOP-Compass

            w = Path(cfg.get("yolo_weights", "weights/toothmap_v1.pt"))
            if not w.exists():
                raise FileNotFoundError(f"tooth map weights not found: {w}")
            self.model = YOLO(str(w))
            self.imgsz = int(cfg.get("yolo_imgsz", 1024))
            self.conf = float(cfg.get("yolo_conf", 0.25))
        elif self.backend != "mock":
            raise ValueError(f"unknown toothmap backend {self.backend}")
        self._scores: dict[int, float] = {}

    # ------------------------------------------------------------------
    def _raw_mask(self, image_path: Path, view: str) -> np.ndarray:
        """Run the backend and return an FDI-valued uint8 mask."""
        if self.backend == "mock":
            side = image_path.with_name(f"{image_path.stem}.toothmap.png")
            m = cv2.imread(str(side), cv2.IMREAD_UNCHANGED)
            if m is None:
                raise FileNotFoundError(f"mock backend needs {side}")
            return m.astype(np.uint8)
        if self.backend == "yolo":
            return self._yolo_mask(image_path)
        m = self._predict(str(image_path), view, self.weight_dir, self.sam_batch_size)  # type: ignore[misc]
        return np.asarray(m).astype(np.uint8)

    def _yolo_mask(self, image_path: Path) -> np.ndarray:
        """Paint YOLO-seg instances into an FDI mask, low confidence first so better ones win overlaps."""
        from dentalai.common import read_image

        img = read_image(image_path)
        h, w = img.shape[:2]
        mask = np.zeros((h, w), np.uint8)
        self._scores = {}
        r = self.model.predict(img, imgsz=self.imgsz, conf=self.conf, retina_masks=True, verbose=False)[0]
        if r.masks is None:
            return mask
        data = r.masks.data.cpu().numpy()
        confs = r.boxes.conf.cpu().numpy()
        clss = r.boxes.cls.cpu().numpy().astype(int)
        for i in np.argsort(confs):
            fdi = int(r.names[int(clss[i])])
            m = data[i]
            if m.shape != (h, w):
                m = cv2.resize(m, (w, h), interpolation=cv2.INTER_LINEAR)
            mask[m > 0.5] = fdi
            self._scores[fdi] = max(self._scores.get(fdi, 0.0), float(confs[i]))
        return mask

    # ------------------------------------------------------------------
    def postprocess(self, mask: np.ndarray, view: str) -> tuple[np.ndarray, list[dict], list[str]]:
        """Remove tiny regions, keep the largest component per FDI and check quadrants.

        Returns (clean mask, teeth list, warnings).
        """
        clean = np.zeros_like(mask)
        teeth: list[dict] = []
        warnings: list[str] = []
        expected = EXPECTED_QUADRANTS.get(view, {1, 2, 3, 4})
        for fdi in sorted(int(v) for v in np.unique(mask) if v != 0):
            if not (11 <= fdi <= 48 and 1 <= fdi % 10 <= 8):
                warnings.append(f"value {fdi} is not a valid permanent FDI number; dropped")
                continue
            n, lab, stats, _ = cv2.connectedComponentsWithStats((mask == fdi).astype(np.uint8), 8)
            if n <= 1:
                continue
            areas = stats[1:, cv2.CC_STAT_AREA]
            k = int(np.argmax(areas)) + 1
            if n > 2 and np.sort(areas)[-2] >= self.min_area:
                warnings.append(f"tooth {fdi} has {n - 1} separate regions; kept the largest")
            area = int(stats[k, cv2.CC_STAT_AREA])
            if area < self.min_area:
                continue
            clean[lab == k] = fdi
            x, y, w, h = (int(v) for v in stats[k, :4])
            sc = self._scores.get(fdi) if hasattr(self, "_scores") else None
            teeth.append({"fdi": fdi, "area_px": area, "bbox": [x, y, x + w, y + h],
                          "score": round(sc, 4) if sc is not None else None})
            # Lateral views also show incisors and canines across the midline (seen in IOP-Compass),
            # so only premolars and molars in the wrong quadrant are suspicious.
            if fdi // 10 not in expected and fdi % 10 >= 4:
                warnings.append(f"tooth {fdi} (quadrant {fdi // 10}) is unexpected in view '{view}'")
        return clean, teeth, warnings

    # ------------------------------------------------------------------
    def run(self, image_path: str | Path, view: str, out_dir: str | Path | None = None) -> tuple[np.ndarray, list[dict]]:
        """Segment one image. When ``out_dir`` is given, writes toothmap_<view>.png and .json."""
        if view not in VIEWS:
            raise ValueError(f"view must be one of {VIEWS}, got {view}")
        image_path = Path(image_path)
        mask, teeth, warnings = self.postprocess(self._raw_mask(image_path, view), view)
        if out_dir is not None:
            out = Path(out_dir)
            out.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(out / f"toothmap_{view}.png"), mask)
            write_json({"view": view, "image": image_path.name, "backend": self.backend,
                        "teeth": teeth, "warnings": warnings}, out / f"toothmap_{view}.json")
        return mask, teeth


def main() -> None:
    """CLI entry point."""
    ap = argparse.ArgumentParser(description="Tooth segmentation + FDI numbering (Task 2.1).")
    ap.add_argument("--image", required=True)
    ap.add_argument("--view", required=True, choices=VIEWS)
    ap.add_argument("--out", required=True)
    ap.add_argument("--config", default="configs/toothmap.yaml")
    args = ap.parse_args()
    mapper = ToothMapper(load_config(args.config))
    _, teeth = mapper.run(args.image, args.view, args.out)
    print(f"{len(teeth)} teeth: {[t['fdi'] for t in teeth]}")


if __name__ == "__main__":
    main()
