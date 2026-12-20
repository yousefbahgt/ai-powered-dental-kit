# Caries screening app: YOLO11 detection, three risk levels and a six-region dental chart (Gradio)
# Run with: python scripts/colab_chart_app.py  (set DENTAL_WEIGHTS and DENTAL_THRESHOLDS first)
import os

import cv2
import numpy as np
import pandas as pd
import yaml
from PIL import Image, ImageDraw, ImageFont

WEIGHTS = os.environ.get("DENTAL_WEIGHTS", "/content/m/export/caries_E2_1024.pt")
THR_FILE = os.environ.get("DENTAL_THRESHOLDS", "/content/m/export/thresholds_E2.yaml")
IMGSZ = 1024

thr = {"t_low": 0.25, "t_med": 0.45, "t_high": 0.65}
if os.path.exists(THR_FILE):
    y = yaml.safe_load(open(THR_FILE)) or {}
    thr.update({k: float(v) for k, v in y.items() if k in thr})
print("thresholds:", thr)

# ---- regions (sextants). Chart is drawn like a standard dental chart: patient's right on the left
REGIONS = ["UR", "UA", "UL", "LR", "LA", "LL"]
REGION_NAME = {"UR": "Upper right posterior", "UA": "Upper anterior", "UL": "Upper left posterior",
               "LR": "Lower right posterior", "LA": "Lower anterior", "LL": "Lower left posterior"}
REGION_TEETH = {"UR": "18-14", "UA": "13-23", "UL": "24-28", "LR": "48-44", "LA": "43-33", "LL": "34-38"}
VIEWS = [("frontal", "Frontal"), ("right", "Right buccal"), ("left", "Left buccal"),
         ("upper", "Upper occlusal"), ("lower", "Lower occlusal")]
VIEW_SEES = {"frontal": ["UA", "LA"], "right": ["UR", "LR"], "left": ["UL", "LL"],
             "upper": ["UR", "UA", "UL"], "lower": ["LR", "LA", "LL"]}
RANK = {"unseen": -1, "none": 0, "low": 1, "medium": 2, "high": 3}
COLORS = {"unseen": (170, 170, 170), "none": (70, 170, 95), "low": (235, 195, 40),
          "medium": (240, 130, 30), "high": (215, 50, 50)}
STATUS_TXT = {"unseen": "not visible", "none": "no finding", "low": "LOW", "medium": "MEDIUM", "high": "HIGH"}


def level(s):
    if s >= thr["t_high"]:
        return "high"
    if s >= thr["t_med"]:
        return "medium"
    return "low"


def region(view, cx, cy, swap):
    """cx, cy are normalized box centers. Default assumes image-left = patient-right."""
    if view in ("right", "left"):
        return ("U" if cy < 0.5 else "L") + ("R" if view == "right" else "L")
    if view == "frontal":
        jaw = "U" if cy < 0.5 else "L"
        pos = "R" if cx < 0.3 else ("L" if cx > 0.7 else "A")
    elif view == "upper":
        jaw, pos = "U", ("A" if cy < 0.35 else ("R" if cx < 0.5 else "L"))
    else:  # lower occlusal
        jaw, pos = "L", ("A" if cy > 0.65 else ("R" if cx < 0.5 else "L"))
    if swap and pos in ("R", "L"):
        pos = "L" if pos == "R" else "R"
    return jaw + pos


def _font(size):
    for p in ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "DejaVuSans-Bold.ttf"]:
        try:
            return ImageFont.truetype(p, size)
        except Exception:
            pass
    return ImageFont.load_default()


def draw_chart(state, counts):
    W, H = 960, 470
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    f_big, f_mid, f_small = _font(26), _font(20), _font(16)
    d.text((20, 12), "Dental Chart (region level)", fill=(20, 30, 50), font=f_big)
    d.text((20, 46), "Patient's RIGHT  <-------------------------------------->  Patient's LEFT", fill=(90, 90, 90), font=f_small)
    bw, bh, gap, x0 = 290, 150, 20, 25
    for jaw, y0 in [("U", 80), ("L", 250)]:
        d.text((x0, y0 - 2), "UPPER" if jaw == "U" else "LOWER", fill=(20, 30, 50), font=f_small)
        for i, pos in enumerate(["R", "A", "L"]):
            r = jaw + pos
            x = x0 + i * (bw + gap)
            box = (x, y0 + 20, x + bw, y0 + 20 + bh)
            d.rounded_rectangle(box, radius=14, fill=COLORS[state[r]], outline=(40, 40, 40), width=2)
            tc = (255, 255, 255) if state[r] in ("high", "medium", "none") else (30, 30, 30)
            d.text((x + 12, y0 + 30), REGION_NAME[r], fill=tc, font=f_small)
            d.text((x + 12, y0 + 55), f"FDI {REGION_TEETH[r]}", fill=tc, font=f_mid)
            d.text((x + 12, y0 + 90), STATUS_TXT[state[r]], fill=tc, font=f_big)
            if counts[r]:
                d.text((x + 12, y0 + 128), f"{counts[r]} finding(s)", fill=tc, font=f_small)
    lx = 25
    for k in ["high", "medium", "low", "none", "unseen"]:
        d.rectangle((lx, 438, lx + 18, 456), fill=COLORS[k])
        d.text((lx + 24, 438), STATUS_TXT[k], fill=(40, 40, 40), font=f_small)
        lx += 175
    return img


def analyze(fr, ri, le, up, lo, swap, conf):
    imgs = dict(zip([v for v, _ in VIEWS], [fr, ri, le, up, lo], strict=False))
    state = {r: "unseen" for r in REGIONS}
    counts = {r: 0 for r in REGIONS}
    gallery, rows = [], []
    for v, name in VIEWS:
        im = imgs[v]
        if im is None:
            continue
        im = np.ascontiguousarray(im[..., :3])
        for r in VIEW_SEES[v]:
            if state[r] == "unseen":
                state[r] = "none"
        res = model.predict(im[..., ::-1].copy(), imgsz=IMGSZ, conf=float(conf), verbose=False)[0]  # RGB->BGR
        h, w = im.shape[:2]
        out = im.copy()
        for b in res.boxes:
            x1, y1, x2, y2 = [float(t) for t in b.xyxy[0].tolist()]
            s = float(b.conf[0])
            lv = level(s)
            reg = region(v, (x1 + x2) / 2 / w, (y1 + y2) / 2 / h, swap)
            counts[reg] += 1
            if RANK[lv] > RANK[state[reg]]:
                state[reg] = lv
            c = COLORS[lv]
            cv2.rectangle(out, (int(x1), int(y1)), (int(x2), int(y2)), c, max(2, w // 300))
            cv2.putText(out, f"{lv} {s:.2f} {reg}", (int(x1), max(22, int(y1) - 8)),
                        cv2.FONT_HERSHEY_SIMPLEX, max(0.6, w / 1600), c, 2)
            rows.append([name, REGION_NAME[reg], REGION_TEETH[reg], lv, round(s, 2)])
        gallery.append((out, f"{name}: {len(res.boxes)} finding(s)"))

    n_views = len(gallery)
    if n_views == 0:
        return None, "ارفع صورة واحدة على الأقل.", [], pd.DataFrame(columns=["View", "Region", "Teeth (FDI)", "Level", "Score"])

    lv_counts = {k: sum(1 for r in rows if r[3] == k) for k in ["high", "medium", "low"]}
    flagged = [r for r in REGIONS if state[r] in ("high", "medium", "low")]
    unseen = [r for r in REGIONS if state[r] == "unseen"]
    md = f"### النتيجة ({n_views} من 5 صور)\n"
    md += f"- عدد الاشتباهات: **{len(rows)}**  (High: {lv_counts['high']} | Medium: {lv_counts['medium']} | Low: {lv_counts['low']})\n"
    if flagged:
        md += "- مناطق محتاجة كشف: " + "، ".join(f"**{REGION_NAME[r]}** (FDI {REGION_TEETH[r]}): {state[r].upper()}" for r in flagged) + "\n"
    else:
        md += "- مفيش اشتباه تسوس ظاهر في المناطق اللي اتصورت.\n"
    if unseen:
        md += "- مناطق **متصورتش**، ومينفعش نقول إنها سليمة: " + "، ".join(REGION_NAME[r] for r in unseen) + "\n"
    md += "\n> ⚠️ أداة Screening مساعدة وليست تشخيص. القرار النهائي لطبيب الأسنان. الـ Chart على مستوى المنطقة، مش رقم سنة بالظبط."
    df = pd.DataFrame(rows, columns=["View", "Region", "Teeth (FDI)", "Level", "Score"])
    return draw_chart(state, counts), md, gallery, df


def build_ui():
    import gradio as gr
    with gr.Blocks(title="AI-Powered Dental Kit") as demo:
        gr.Markdown("# AI-Powered Dental Kit: Caries Screening and Dental Chart\nارفع الـ 5 صور القياسية (أو أي عدد منهم) واضغط **Analyze**.")
        with gr.Row():
            ins = [gr.Image(type="numpy", label=n, height=220) for _, n in VIEWS]
        with gr.Row():
            swap = gr.Checkbox(label="الصور معكوسة (Mirror): بدّل يمين/شمال", value=False)
            conf = gr.Slider(0.05, 0.9, value=thr["t_low"], step=0.05, label="Min confidence")
        btn = gr.Button("Analyze", variant="primary")
        chart = gr.Image(label="Dental Chart")
        md = gr.Markdown()
        gal = gr.Gallery(label="Detections", columns=3, height="auto")
        tbl = gr.Dataframe(label="Findings")
        btn.click(analyze, [*ins, swap, conf], [chart, md, gal, tbl])
    return demo


if __name__ == "__main__":
    from ultralytics import YOLO
    model = YOLO(WEIGHTS)
    build_ui().launch(share=True, debug=False)
