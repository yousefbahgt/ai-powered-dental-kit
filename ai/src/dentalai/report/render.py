"""Task 4.2: render the Dental Chart (odontogram PNG/SVG), per-view overlays and a PDF report.

Odontogram layout follows the dentist's view of the patient (standard FDI chart):
    upper row: 18 ... 11 | 21 ... 28
    lower row: 48 ... 41 | 31 ... 38
Colour is never the only cue: every status also has a symbol (OK, ?, !, !!, !!!).

Usage:
    python -m dentalai.report.render --session path/to/session
"""

from __future__ import annotations

import argparse
import datetime as dt
from pathlib import Path
from typing import Any

import cv2
import matplotlib

matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np

from dentalai.common import VIEWS, load_config, read_image, read_json, rle_to_mask, write_image
from dentalai.toothmap.visualize import draw_toothmap

UPPER = [18, 17, 16, 15, 14, 13, 12, 11, 21, 22, 23, 24, 25, 26, 27, 28]
LOWER = [48, 47, 46, 45, 44, 43, 42, 41, 31, 32, 33, 34, 35, 36, 37, 38]

STYLE = {
    "no_finding": {"color": "#4CAF50", "symbol": "OK", "hatch": None, "label": "No finding"},
    "not_visible": {"color": "#BDBDBD", "symbol": "?", "hatch": "///", "label": "Not visible"},
    "low": {"color": "#FFEB3B", "symbol": "!", "hatch": None, "label": "Suspicious (low)"},
    "medium": {"color": "#FF9800", "symbol": "!!", "hatch": None, "label": "Suspicious (medium)"},
    "high": {"color": "#F44336", "symbol": "!!!", "hatch": None, "label": "Suspicious (high)"},
}
LEVEL_BGR = {"low": (59, 235, 255), "medium": (0, 152, 255), "high": (54, 67, 244)}


def _style_key(t: dict[str, Any]) -> str:
    return t.get("level", "low") if t["status"] == "suspicious" else t["status"]


def render_odontogram(chart: dict[str, Any], out_png: str | Path, out_svg: str | Path | None = None) -> None:
    """Draw the 32-tooth chart with colours, hatching and symbols."""
    fig, ax = plt.subplots(figsize=(13, 3.6))
    ax.set_xlim(-0.6, 16.6)
    ax.set_ylim(-0.9, 2.9)
    ax.axis("off")
    for row_y, row in ((1.6, UPPER), (0.2, LOWER)):
        for i, fdi in enumerate(row):
            t = chart["teeth"].get(str(fdi), {"status": "not_visible"})
            st = STYLE[_style_key(t)]
            x = i + (0.25 if i >= 8 else 0)
            ax.add_patch(mpatches.FancyBboxPatch((x, row_y), 0.85, 1.0, boxstyle="round,pad=0.02,rounding_size=0.12",
                                                 facecolor=st["color"], edgecolor="#424242", hatch=st["hatch"], lw=1))
            ax.text(x + 0.425, row_y + 0.72, str(fdi), ha="center", va="center", fontsize=10, weight="bold")
            ax.text(x + 0.425, row_y + 0.3, st["symbol"], ha="center", va="center", fontsize=9)
    ax.plot([8.12, 8.12], [0.1, 2.7], color="#424242", lw=1.5)
    ax.plot([-0.4, 16.5], [1.4, 1.4], color="#424242", lw=0.8, ls=":")
    ax.text(-0.5, 2.1, "Upper", rotation=90, va="center", fontsize=9)
    ax.text(-0.5, 0.7, "Lower", rotation=90, va="center", fontsize=9)
    ax.text(0, 2.75, "Patient right", fontsize=8, color="#616161")
    ax.text(16.4, 2.75, "Patient left", fontsize=8, color="#616161", ha="right")
    handles = [mpatches.Patch(facecolor=s["color"], edgecolor="#424242", hatch=s["hatch"],
                              label=f"{s['symbol']}  {s['label']}") for s in STYLE.values()]
    ax.legend(handles=handles, loc="lower center", ncol=5, fontsize=8, frameon=False, bbox_to_anchor=(0.5, -0.12))
    sid = chart.get("session_id", "")
    ax.set_title(f"Dental chart  {sid}   (screening only, not a diagnosis)", fontsize=11)
    fig.tight_layout()
    fig.savefig(out_png, dpi=150)
    if out_svg:
        fig.savefig(out_svg)
    plt.close(fig)


def render_overlay(image: np.ndarray, toothmap: np.ndarray | None, findings: dict[str, Any] | None,
                   thr: dict[str, float], max_side: int = 1024) -> np.ndarray:
    """Photo + tooth outlines + FDI numbers + findings coloured by level (findings < t_low hidden)."""
    from dentalai.fusion.fuse import score_level

    out = draw_toothmap(image, toothmap, alpha=0.25) if toothmap is not None else image.copy()
    scale = max(image.shape[:2]) / 1000.0
    for f in (findings or {}).get("findings", []):
        if float(f["score"]) < float(thr["t_low"]):
            continue
        lvl = score_level(float(f["score"]), thr)
        col = LEVEL_BGR[lvl]
        if f.get("mask_rle"):
            m = rle_to_mask(f["mask_rle"]).astype(np.uint8)
            cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            cv2.drawContours(out, cnts, -1, col, max(2, int(3 * scale)))
        x1, y1, x2, y2 = (int(v) for v in f["bbox"])
        cv2.rectangle(out, (x1, y1), (x2, y2), col, max(2, int(3 * scale)))
        cv2.putText(out, f"{lvl} {float(f['score']):.2f}", (x1, max(12, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX,
                    0.5 * max(scale, 0.6), col, max(1, int(2 * scale)), cv2.LINE_AA)
    s = max_side / max(out.shape[:2])
    if s < 1:
        out = cv2.resize(out, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    return out


def _ar(text: str) -> str:
    """Shape and reorder Arabic so reportlab draws it correctly."""
    import arabic_reshaper
    from bidi.algorithm import get_display

    return get_display(arabic_reshaper.reshape(text))


def render_pdf(session_dir: Path, chart: dict[str, Any], cfg: dict[str, Any], out_pdf: Path) -> None:
    """Build the PDF: header, odontogram, suspicious teeth table, overlays, disclaimer."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Image as RLImage
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    font = "Helvetica"
    fp = cfg.get("font_path")
    if fp and Path(fp).exists():
        pdfmetrics.registerFont(TTFont("ReportFont", fp))
        font = "ReportFont"
    body = ParagraphStyle("b", fontName=font, fontSize=10, leading=14)
    title = ParagraphStyle("t", fontName=font, fontSize=16, leading=20)
    rtl = ParagraphStyle("r", fontName=font, fontSize=11, leading=16, alignment=2)
    doc = SimpleDocTemplate(str(out_pdf), pagesize=A4, leftMargin=1.5 * cm, rightMargin=1.5 * cm,
                            topMargin=1.5 * cm, bottomMargin=1.5 * cm)
    width = A4[0] - 3 * cm
    story: list[Any] = []
    sess = read_json(session_dir / "session.json") if (session_dir / "session.json").exists() else {}
    story.append(Paragraph("AI-Powered Dental Kit: screening report", title))
    story.append(Paragraph(f"Session: {chart.get('session_id', '')} &nbsp;&nbsp; Patient: {sess.get('patient_id', '-')}"
                           f" &nbsp;&nbsp; Captured: {sess.get('captured_at', '-')} &nbsp;&nbsp; "
                           f"Report: {dt.datetime.now().strftime('%Y-%m-%d %H:%M')}", body))
    story.append(Spacer(1, 8))
    odo = session_dir / "report" / "odontogram.png"
    story.append(RLImage(str(odo), width=width, height=width * 3.6 / 13))
    story.append(Spacer(1, 8))
    susp = [(int(k), v) for k, v in chart["teeth"].items() if v["status"] == "suspicious"]
    susp.sort(key=lambda kv: ({"high": 0, "medium": 1, "low": 2}[kv[1]["level"]], kv[0]))
    s = chart.get("summary", {})
    story.append(Paragraph(f"Suspicious teeth: {s.get('suspicious', 0)} &nbsp; No finding: {s.get('no_finding', 0)}"
                           f" &nbsp; Not visible: {s.get('not_visible', 0)}", body))
    if susp:
        data = [["Tooth (FDI)", "Level", "Max score", "Seen with finding in"]]
        data += [[str(k), v["level"], f"{v['max_score']:.2f}", ", ".join(v["views"])] for k, v in susp]
        tbl = Table(data, colWidths=[3 * cm, 3 * cm, 3 * cm, width - 9 * cm])
        tbl.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), font), ("FONTSIZE", (0, 0), (-1, -1), 9),
                                 ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEEEEE")),
                                 ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#9E9E9E"))]))
        story.append(tbl)
    story.append(Spacer(1, 10))
    ovs = [session_dir / "report" / f"overlay_{v}.jpg" for v in VIEWS]
    ovs = [p for p in ovs if p.exists()]
    cells = []
    for p in ovs:
        img = cv2.imread(str(p))
        h, w = img.shape[:2]
        cw = width / 2 - 6
        cells.append([RLImage(str(p), width=cw, height=cw * h / w), Paragraph(p.stem.replace("overlay_", "View: "), body)])
    rows = []
    for i in range(0, len(cells), 2):
        pair = cells[i:i + 2]
        rows.append([c[0] for c in pair] + ([""] if len(pair) == 1 else []))
        rows.append([c[1] for c in pair] + ([""] if len(pair) == 1 else []))
    if rows:
        story.append(Table(rows, colWidths=[width / 2, width / 2]))
    story.append(Spacer(1, 12))
    story.append(Paragraph(_ar(cfg.get("disclaimer_ar", "")), rtl))
    story.append(Paragraph("This report is a preliminary screening aid, not a diagnosis. "
                           "Interproximal and subsurface caries are not assessed. Please see a dentist.", body))
    doc.build(story)


def render_session(session_dir: str | Path, cfg: dict[str, Any], thr: dict[str, float]) -> dict[str, str]:
    """Render odontogram, overlays and PDF for a session folder that already has chart.json."""
    d = Path(session_dir)
    chart = read_json(d / "chart.json")
    rep = d / "report"
    rep.mkdir(exist_ok=True)
    render_odontogram(chart, rep / "odontogram.png", rep / "odontogram.svg")
    sess = read_json(d / "session.json") if (d / "session.json").exists() else {"images": []}
    paths = {im["view"]: d / im["path"] if not Path(im["path"]).is_absolute() else Path(im["path"])
             for im in sess.get("images", [])}
    for v in VIEWS:
        img_p = paths.get(v) or next((p for p in d.glob(f"{v}.*") if p.suffix.lower() in (".jpg", ".jpeg", ".png")), None)
        if img_p is None or not Path(img_p).exists():
            continue
        tm = cv2.imread(str(d / f"toothmap_{v}.png"), cv2.IMREAD_UNCHANGED) if (d / f"toothmap_{v}.png").exists() else None
        fj = read_json(d / f"findings_{v}.json") if (d / f"findings_{v}.json").exists() else None
        write_image(rep / f"overlay_{v}.jpg", render_overlay(read_image(img_p), tm, fj, thr, int(cfg.get("overlay_max_side", 1024))))
    render_pdf(d, chart, cfg, rep / "report.pdf")
    return {"odontogram": str(rep / "odontogram.png"), "pdf": str(rep / "report.pdf")}


def main() -> None:
    """CLI entry point."""
    ap = argparse.ArgumentParser(description="Render the dental chart report (Task 4.2).")
    ap.add_argument("--session", required=True)
    ap.add_argument("--config", default="configs/report.yaml")
    ap.add_argument("--thresholds", default="configs/thresholds.yaml")
    args = ap.parse_args()
    print(render_session(args.session, load_config(args.config), load_config(args.thresholds)))


if __name__ == "__main__":
    main()
