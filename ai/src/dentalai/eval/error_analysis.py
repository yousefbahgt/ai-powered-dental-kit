"""Task 6.2: contact sheets for every false negative and false positive, plus a CSV to label causes.

For each error tooth the sheet shows a crop of that tooth from every view where it appears, with the
tooth outline and the findings drawn. The CSV has an empty ``cause`` column to fill by hand, using
the categories in the plan (tooth map miss, wrong number, model miss, not visible, staining,
amalgam, reflection).

Usage:
    python -m dentalai.eval.error_analysis --teeth outputs/e2e/e2e_teeth.csv --sessions data/test_sessions --out outputs/errors
"""

from __future__ import annotations

import argparse
from pathlib import Path

import cv2
import numpy as np
import pandas as pd

from dentalai.common import VIEWS, read_image, read_json, write_image

CAUSES = ["toothmap_miss", "wrong_number", "model_miss", "not_visible", "staining", "amalgam", "reflection", "other"]


def tooth_crops(session_dir: Path, fdi: int, size: int = 220, margin: float = 0.35) -> list[tuple[str, np.ndarray]]:
    """Crops of one tooth from every view where its tooth map region exists."""
    out = []
    sess = read_json(session_dir / "session.json") if (session_dir / "session.json").exists() else {"images": []}
    paths = {im["view"]: session_dir / im["path"] for im in sess.get("images", [])}
    for v in VIEWS:
        tm_p = session_dir / f"toothmap_{v}.png"
        if not tm_p.exists() or v not in paths or not paths[v].exists():
            continue
        tm = cv2.imread(str(tm_p), cv2.IMREAD_UNCHANGED)
        ys, xs = np.nonzero(tm == fdi)
        if not len(xs):
            continue
        img = read_image(paths[v])
        x1, x2, y1, y2 = xs.min(), xs.max(), ys.min(), ys.max()
        mx, my = int((x2 - x1) * margin) + 10, int((y2 - y1) * margin) + 10
        X1, Y1 = max(0, x1 - mx), max(0, y1 - my)
        X2, Y2 = min(img.shape[1], x2 + mx), min(img.shape[0], y2 + my)
        vis = img.copy()
        cnts, _ = cv2.findContours((tm == fdi).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(vis, cnts, -1, (255, 255, 0), 2)
        fj = session_dir / f"findings_{v}.json"
        if fj.exists():
            for f in read_json(fj)["findings"]:
                a, b, c, d = (int(t) for t in f["bbox"])
                cv2.rectangle(vis, (a, b), (c, d), (0, 0, 255), 2)
                cv2.putText(vis, f"{f['score']:.2f}", (a, max(10, b - 3)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 1)
        crop = vis[Y1:Y2, X1:X2]
        s = size / max(crop.shape[:2])
        crop = cv2.resize(crop, (max(1, int(crop.shape[1] * s)), max(1, int(crop.shape[0] * s))))
        out.append((v, crop))
    return out


def run(teeth_csv: str | Path, sessions_root: str | Path, out_dir: str | Path, size: int = 220) -> pd.DataFrame:
    """Write one PNG per error tooth and errors_to_label.csv."""
    df = pd.read_csv(teeth_csv)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    sessions = {p.parent.name: p.parent for p in Path(sessions_root).rglob("session.json")}
    for p in Path(sessions_root).rglob("chart.json"):
        sessions.setdefault(str(read_json(p).get("session_id", p.parent.name)), p.parent)
    rows = []
    errs = df[(df.y != df.p)]
    for r in errs.itertuples():
        kind = "FN" if r.y == 1 else "FP"
        d = sessions.get(str(r.session_id))
        crops = tooth_crops(d, int(r.fdi), size) if d is not None else []
        name = f"{kind}_{r.session_id}_{int(r.fdi)}.png"
        if crops:
            canvas = np.full((size + 24, size * len(crops), 3), 255, np.uint8)
            for i, (v, c) in enumerate(crops):
                canvas[24:24 + c.shape[0], i * size:i * size + c.shape[1]] = c
                cv2.putText(canvas, v, (i * size + 4, 17), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1)
            cv2.putText(canvas, f"{kind} tooth {int(r.fdi)}", (canvas.shape[1] - 140, 17), cv2.FONT_HERSHEY_SIMPLEX,
                        0.5, (0, 0, 200), 1)
            write_image(out / name, canvas)
        rows.append({"kind": kind, "session_id": r.session_id, "fdi": int(r.fdi), "status": r.status,
                     "max_score": getattr(r, "max_score", None), "views_with_tooth": len(crops),
                     "sheet": name if crops else "", "cause": "not_visible" if (kind == "FN" and not crops) else ""})
    res = pd.DataFrame(rows, columns=["kind", "session_id", "fdi", "status", "max_score", "views_with_tooth", "sheet", "cause"])
    res.to_csv(out / "errors_to_label.csv", index=False)
    (out / "CAUSES.txt").write_text("\n".join(CAUSES) + "\n")
    return res


def main() -> None:
    """CLI entry point."""
    ap = argparse.ArgumentParser(description="Error analysis sheets (Task 6.2).")
    ap.add_argument("--teeth", required=True, help="e2e_teeth.csv from eval_e2e")
    ap.add_argument("--sessions", required=True)
    ap.add_argument("--out", default="outputs/errors")
    args = ap.parse_args()
    r = run(args.teeth, args.sessions, args.out)
    print(r.kind.value_counts().to_dict() if len(r) else "no errors")


if __name__ == "__main__":
    main()
