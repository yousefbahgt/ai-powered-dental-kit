"""Task 5.1: rule-based image quality gate with Arabic messages for the capture app.

Metrics:
    blur         variance of the Laplacian on grayscale (low = blurry)
    brightness   mean of HSV V channel in [0, 1]
    overexposed  fraction of pixels above 250 in all three channels (glare, flash)
    resolution   width and height

Usage:
    python -m dentalai.capture.quality --image photo.jpg
"""

from __future__ import annotations

import argparse
from typing import Any

import cv2
import numpy as np

from dentalai.common import load_config, read_image

MESSAGES = {
    "blur": "الصورة مهزوزة، ثبّت الكاميرا وصوّر تاني.",
    "dark": "الصورة ضلمة، قرّب الإضاءة أو شغّل الـ LED وصوّر تاني.",
    "bright": "الصورة منوّرة زيادة، قلّل الإضاءة وصوّر تاني.",
    "overexposed": "فيه انعكاس ضوء قوي على الأسنان، نشّف الأسنان وغيّر زاوية الإضاءة.",
    "resolution": "دقة الصورة أقل من المطلوب، استخدم كاميرا الشنطة بالإعدادات الصح.",
}


def metrics(image: np.ndarray, max_side: int = 1600) -> dict[str, float]:
    """Compute the raw quality metrics. Large images are resized first so blur stays comparable."""
    h, w = image.shape[:2]
    s = max_side / max(h, w)
    small = cv2.resize(image, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else image
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    v = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)[..., 2]
    over = np.all(small > 250, axis=2).mean()
    return {
        "blur": round(float(cv2.Laplacian(gray, cv2.CV_64F).var()), 2),
        "brightness": round(float(v.mean() / 255.0), 4),
        "overexposed": round(float(over), 5),
        "width": int(w),
        "height": int(h),
    }


def check(image: np.ndarray, cfg: dict[str, Any]) -> dict[str, Any]:
    """Run the gate. Returns {"passed", "metrics", "reasons", "messages"}."""
    m = metrics(image)
    reasons = []
    if m["blur"] < float(cfg.get("min_blur", 100)):
        reasons.append("blur")
    if m["brightness"] < float(cfg.get("min_brightness", 0.25)):
        reasons.append("dark")
    if m["brightness"] > float(cfg.get("max_brightness", 0.9)):
        reasons.append("bright")
    if m["overexposed"] > float(cfg.get("max_overexposed", 0.05)):
        reasons.append("overexposed")
    # orientation independent: compare long side with long side and short with short
    need_long = max(int(cfg.get("min_width", 0)), int(cfg.get("min_height", 0)))
    need_short = min(int(cfg.get("min_width", 0)), int(cfg.get("min_height", 0)))
    if max(m["width"], m["height"]) < need_long or min(m["width"], m["height"]) < need_short:
        reasons.append("resolution")
    return {"passed": not reasons, "metrics": m, "reasons": reasons, "messages": [MESSAGES[r] for r in reasons]}


def main() -> None:
    """CLI entry point."""
    ap = argparse.ArgumentParser(description="Image quality gate (Task 5.1).")
    ap.add_argument("--image", required=True)
    ap.add_argument("--config", default="configs/quality.yaml")
    args = ap.parse_args()
    r = check(read_image(args.image), load_config(args.config))
    print(r)


if __name__ == "__main__":
    main()
