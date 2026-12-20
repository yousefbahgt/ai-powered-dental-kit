"""Task 5.2: Gradio capture wizard for the demo (Arabic, right to left).

Five steps, one per view (front, right, left, upper, lower). Each photo goes through the quality
gate before the wizard moves on. After the fifth photo the session is saved with session.json,
the pipeline runs and the chart, overlays and PDF are shown.

Usage:
    python scripts/app.py                                   # real models
    python scripts/app.py --toothmap-backend mock --findings-backend mock   # offline demo only
Reference photos for each step are read from assets/views/<view>.jpg when present.
"""

from __future__ import annotations

import argparse
import datetime as dt
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from dentalai.capture.quality import check
from dentalai.common import VIEWS, load_config, write_json
from dentalai.pipeline import run_session

VIEW_AR = {
    "front": "الأمامية: الأسنان مقفولة، والـ retractor مفتوح، والكاميرا في نص الفم",
    "right": "الجانب اليمين: لف الكاميرا ناحية يمين المريض، وخلي الضروس الخلفية باينة",
    "left": "الجانب الشمال: لف الكاميرا ناحية شمال المريض، وخلي الضروس الخلفية باينة",
    "upper": "الفك العلوي: صوّر من المراية، والفم مفتوح على الآخر",
    "lower": "الفك السفلي: صوّر من المراية، واللسان مرفوع لورا",
}

RTL_CSS = "<style>.gradio-container{direction:rtl;text-align:right;font-family:Tahoma,Arial,sans-serif}</style>"


def build_app(pipeline_cfg: dict[str, Any], sessions_root: Path, toothmap_backend: str | None,
              findings_backend: str | None):
    """Create the Gradio Blocks app (not launched)."""
    import gradio as gr

    qcfg = load_config(pipeline_cfg["quality_config"])

    def _step_text(i: int) -> str:
        return f"### خطوة {i + 1} من 5\n\n{VIEW_AR[VIEWS[i]]}"

    def _ref(i: int):
        p = Path("assets/views") / f"{VIEWS[i]}.jpg"
        return str(p) if p.exists() else None

    def submit(photo: np.ndarray | None, step: int, saved: dict[str, str], patient_id: str):
        if photo is None:
            return step, saved, "صوّر أو ارفع صورة الأول.", _step_text(step), _ref(step), None, None, None, None
        bgr = cv2.cvtColor(photo, cv2.COLOR_RGB2BGR)
        q = check(bgr, qcfg)
        if not q["passed"]:
            msg = "الصورة اترفضت:\n" + "\n".join(f"- {m}" for m in q["messages"])
            return step, saved, msg, _step_text(step), _ref(step), photo, None, None, None
        sid = saved.get("_sid") or dt.datetime.now().strftime("S%Y%m%d_%H%M%S")
        d = sessions_root / sid
        d.mkdir(parents=True, exist_ok=True)
        view = VIEWS[step]
        cv2.imwrite(str(d / f"{view}.jpg"), bgr, [cv2.IMWRITE_JPEG_QUALITY, 95])
        saved = {**saved, "_sid": sid, view: f"{view}.jpg"}
        step += 1
        if step < len(VIEWS):
            return step, saved, f"تمام، صورة {view} اتحفظت.", _step_text(step), _ref(step), None, None, None, None
        session = {"session_id": sid, "patient_id": patient_id or "unknown",
                   "captured_at": dt.datetime.now().isoformat(timespec="seconds"), "device": "dental-ai-bag",
                   "images": [{"view": v, "path": saved[v]} for v in VIEWS]}
        write_json(session, d / "session.json")
        r = run_session(d, pipeline_cfg, force=True, toothmap_backend=toothmap_backend, findings_backend=findings_backend)
        s = r["chart"]["summary"]
        msg = (f"التحليل خلص. أسنان مشتبه فيها: {s['suspicious']}، من غير ملاحظات: {s['no_finding']}، "
               f"مش ظاهرة: {s['not_visible']}.\n\nده فحص مبدئي ومش تشخيص. لازم مراجعة دكتور أسنان.")
        rep = d / "report"
        gallery = [(str(rep / f"overlay_{v}.jpg"), v) for v in VIEWS if (rep / f"overlay_{v}.jpg").exists()]
        return 0, {}, msg, _step_text(0), _ref(0), None, str(rep / "odontogram.png"), gallery, str(rep / "report.pdf")

    with gr.Blocks(title="AI-Powered Dental Kit") as app:
        gr.HTML(RTL_CSS)
        gr.Markdown("# شنطة السنان: فحص مبدئي بالصور")
        step = gr.State(0)
        saved = gr.State({})
        with gr.Row():
            patient = gr.Textbox(label="كود المريض (مش الاسم)", scale=1)
        instr = gr.Markdown(_step_text(0))
        with gr.Row():
            ref = gr.Image(label="الزاوية المطلوبة", value=_ref(0), interactive=False, height=240)
            photo = gr.Image(label="الصورة", sources=["webcam", "upload"], type="numpy", height=360)
        btn = gr.Button("افحص الصورة وكمّل", variant="primary")
        status = gr.Markdown()
        with gr.Row():
            chart = gr.Image(label="Dental Chart", interactive=False)
        overlays = gr.Gallery(label="الصور بعد التحليل", columns=3)
        pdf = gr.File(label="تقرير PDF")
        btn.click(submit, [photo, step, saved, patient], [step, saved, status, instr, ref, photo, chart, overlays, pdf])
    return app


def main() -> None:
    """CLI entry point."""
    ap = argparse.ArgumentParser(description="Capture wizard (Task 5.2).")
    ap.add_argument("--config", default="configs/pipeline.yaml")
    ap.add_argument("--sessions", default="data/sessions")
    ap.add_argument("--toothmap-backend", choices=["segmentanytooth", "mock"])
    ap.add_argument("--findings-backend", choices=["yolo", "mock"])
    ap.add_argument("--share", action="store_true", help="public Gradio link (needed on Colab)")
    ap.add_argument("--port", type=int, default=7860)
    args = ap.parse_args()
    if args.toothmap_backend == "mock" or args.findings_backend == "mock":
        print("Mock backends need <view>.toothmap.png / <view>.caries.json next to each photo; "
              "they only make sense with scripts/make_demo_session.py data.")
    app = build_app(load_config(args.config), Path(args.sessions), args.toothmap_backend, args.findings_backend)
    app.launch(share=args.share, server_port=args.port)


if __name__ == "__main__":
    main()
