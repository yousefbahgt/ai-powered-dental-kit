"""Create synthetic demo sessions (images + mock model outputs) and a matching GT CSV.

Usage:
    python scripts/make_demo_session.py --out data/demo_sessions --n 3
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from dentalai.synth import write_demo_session


def main() -> None:
    """CLI entry point."""
    ap = argparse.ArgumentParser(description="Write synthetic sessions for the offline demo.")
    ap.add_argument("--out", default="data/demo_sessions")
    ap.add_argument("--n", type=int, default=3)
    args = ap.parse_args()
    rows = []
    teeth_sets = [{16, 21, 36}, {11, 46}, {26, 33, 47}, set(), {14, 24}]
    for i in range(args.n):
        sid = f"S{i + 1:04d}"
        gt = write_demo_session(Path(args.out) / sid, sid, f"P{i + 1:04d}", seed=i, caries_teeth=teeth_sets[i % len(teeth_sets)])
        rows += [{"session_id": sid, "patient_id": f"P{i + 1:04d}", "fdi": k, "gt": v} for k, v in gt.items()]
    pd.DataFrame(rows).to_csv(Path(args.out) / "gt_teeth.csv", index=False)
    print(f"wrote {args.n} sessions and gt_teeth.csv to {args.out}")


if __name__ == "__main__":
    main()
