"""Draw an FDI tooth map over the photo, with the tooth number on each tooth (Task 2.1 overlay).

Usage:
    python -m dentalai.toothmap.visualize --image front.jpg --mask toothmap_front.png --out overlay.png
"""

from __future__ import annotations

import argparse
import zlib

import cv2
import numpy as np

from dentalai.common import read_image, write_image


def fdi_color(fdi: int) -> tuple[int, int, int]:
    """Stable, fairly distinct colour per FDI number (BGR)."""
    h = zlib.crc32(str(fdi).encode()) % 180
    hsv = np.uint8([[[h, 200, 255]]])
    b, g, r = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)[0, 0]
    return int(b), int(g), int(r)


def draw_toothmap(image: np.ndarray, mask: np.ndarray, alpha: float = 0.35, labels: bool = True) -> np.ndarray:
    """Return a copy of ``image`` with coloured tooth regions, outlines and FDI numbers."""
    out = image.copy()
    color_layer = np.zeros_like(image)
    for fdi in (int(v) for v in np.unique(mask) if v != 0):
        color_layer[mask == fdi] = fdi_color(fdi)
    region = mask > 0
    out[region] = cv2.addWeighted(image, 1 - alpha, color_layer, alpha, 0)[region]
    scale = max(image.shape[:2]) / 1000.0
    for fdi in (int(v) for v in np.unique(mask) if v != 0):
        m = (mask == fdi).astype(np.uint8)
        cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(out, cnts, -1, fdi_color(fdi), max(1, int(2 * scale)))
        if labels:
            M = cv2.moments(m)
            if M["m00"] > 0:
                cx, cy = int(M["m10"] / M["m00"]), int(M["m01"] / M["m00"])
                fs = 0.6 * max(scale, 0.5)
                cv2.putText(out, str(fdi), (cx - int(12 * fs), cy + int(8 * fs)), cv2.FONT_HERSHEY_SIMPLEX,
                            fs, (0, 0, 0), max(2, int(4 * scale)), cv2.LINE_AA)
                cv2.putText(out, str(fdi), (cx - int(12 * fs), cy + int(8 * fs)), cv2.FONT_HERSHEY_SIMPLEX,
                            fs, (255, 255, 255), max(1, int(2 * scale)), cv2.LINE_AA)
    return out


def main() -> None:
    """CLI entry point."""
    ap = argparse.ArgumentParser(description="Overlay an FDI tooth map on a photo.")
    ap.add_argument("--image", required=True)
    ap.add_argument("--mask", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    img = read_image(args.image)
    mask = cv2.imread(args.mask, cv2.IMREAD_UNCHANGED)
    write_image(args.out, draw_toothmap(img, mask))


if __name__ == "__main__":
    main()
