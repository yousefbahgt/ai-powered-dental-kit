import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

plt.rcParams["font.family"] = "DejaVu Sans"
NAVY = "#1F3A5F"
PAL = {  # fill, edge  (monochrome navy / grey)
    "mcu": ("#1F3A5F", "#1F3A5F"),
    "power": ("#FFFFFF", "#6E7887"),
    "act": ("#F4F7FB", "#1F3A5F"),
    "inp": ("#FFFFFF", "#8A94A3"),
    "com": ("#F4F7FB", "#2E5C8A"),
    "ai": ("#E8EEF6", "#2E5C8A"),
}

def box(ax, x, y, w, h, title, sub="", kind="inp", tsize=10.5):
    f, e = PAL[kind]
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.12",
                                fc=f, ec=e, lw=1.6))
    tc = "white" if kind == "mcu" else "#1B2533"
    if sub:
        ax.text(x + w/2, y + h*0.62, title, ha="center", va="center", fontsize=tsize, weight="bold", color=tc)
        ax.text(x + w/2, y + h*0.30, sub, ha="center", va="center", fontsize=8.3, color=tc if kind=="mcu" else "#3A4656")
    else:
        ax.text(x + w/2, y + h/2, title, ha="center", va="center", fontsize=tsize, weight="bold", color=tc)
    return (x, y, w, h)

def arrow(ax, p, q, color="#4A5565", both=False, ls="-", label=None, lpos=0.5, loff=(0,0.12), lw=1.4):
    a = FancyArrowPatch(p, q, arrowstyle="<|-|>" if both else "-|>", mutation_scale=11,
                        color=color, lw=lw, linestyle=ls, shrinkA=0, shrinkB=0)
    ax.add_patch(a)
    if label:
        mx = p[0] + (q[0]-p[0])*lpos + loff[0]; my = p[1] + (q[1]-p[1])*lpos + loff[1]
        ax.text(mx, my, label, ha="center", va="bottom", fontsize=7.6, color="#3A4656",
                bbox=dict(fc="white", ec="none", pad=0.6))

def system_diagram(path):
    fig, ax = plt.subplots(figsize=(16, 10.9))
    ax.set_xlim(0, 16); ax.set_ylim(0, 10.9); ax.axis("off")

    # ---- MCU
    box(ax, 6.1, 4.1, 3.8, 2.4, "Arduino Mega 2560", "Control firmware\ninterlocks, timers, telemetry", "mcu", 13)

    # ---- Power chain (left)
    ax.text(0.35, 10.3, "POWER", fontsize=9, weight="bold", color="#1F3A5F")
    pw = [("AC mains", ""), ("12 V / 20 A PSU", "SMPS"), ("Fuse", ""), ("Main switch", "ON / OFF"), ("Emergency stop", "in 12 V line")]
    ys = [9.1, 7.85, 6.75, 5.65, 4.45]
    for (t, s), y in zip(pw, ys):
        box(ax, 0.35, y, 2.5, 0.85 if s else 0.7, t, s, "power", 9.5)
    for i in range(len(ys)-1):
        arrow(ax, (1.6, ys[i]), (1.6, ys[i+1] + (0.85 if pw[i+1][1] else 0.7)), color="#7A8494")
    box(ax, 0.35, 2.9, 2.5, 0.95, "12 V DC bus", "feeds all MOSFET stages", "power", 9.5)
    arrow(ax, (1.6, 4.45), (1.6, 3.85), color="#7A8494")
    box(ax, 3.6, 3.0, 1.9, 0.95, "USB 5 V", "Mega + HC-05", "power", 9.5)
    arrow(ax, (5.5, 3.47), (6.1, 4.35), color="#7A8494")

    # ---- Actuators (right)
    ax.text(11.3, 10.3, "ACTUATORS (12 V, MOSFET-switched)", fontsize=9, weight="bold", color="#1F3A5F")
    acts = [("Water pump", "12 V DC", "D5"), ("Air pump", "12 V DC", "D6"), ("Vacuum pump", "12 V DC, suction", "D3"),
            ("3 W blue LED", "light curing, 20 s auto-off", "D9"), ("Dental micromotor", "speed by PWM 0-255", "D11 PWM")]
    ay = [8.95, 7.6, 6.25, 4.9, 3.55]
    for (t, s, pin), y in zip(acts, ay):
        box(ax, 11.3, y, 2.0, 0.95, "MOSFET", "driver", "act", 9)
        box(ax, 13.75, y, 2.0, 0.95, t, s, "act", 9)
        arrow(ax, (13.3, y + 0.47), (13.75, y + 0.47), color="#1F3A5F")
        arrow(ax, (9.9, 5.3), (11.3, y + 0.47), color="#1F3A5F", label=pin, lpos=0.62, loff=(0, 0.02))
    # 12V bus to MOSFETs
    ax.plot([1.6, 1.6], [2.9, 0.3], color="#7A8494", lw=1.4)
    ax.plot([1.6, 11.05, 11.05], [0.3, 0.3, 9.15], color="#7A8494", lw=1.4, ls=(0, (5, 3)))
    for y in ay:
        arrow(ax, (11.05, y + 0.2), (11.3, y + 0.2), color="#7A8494", lw=1.1)
    ax.text(11.0, 0.38, "12 V to all driver stages", fontsize=7.8, color="#7A8494", ha="right")

    # ---- Inputs (bottom)
    ax.text(3.6, 0.45, "OPERATOR INPUTS AND SENSORS", fontsize=9, weight="bold", color="#1F3A5F")
    ins = [("Foot pedal", "D2"), ("Suction button", "D4"), ("LED button", "D8"), ("Water float", "D7"), ("Waste float", "D10")]
    xs = [3.6, 5.05, 6.5, 7.95, 9.4]
    for (t, pin), x in zip(ins, xs):
        box(ax, x, 0.75, 1.3, 0.95, t, pin, "inp", 8.6)
        arrow(ax, (x + 0.65, 1.7), (6.6 + (x-3.6)*0.55, 4.1), color="#6E7887", lw=1.1)

    # ---- LCD
    box(ax, 3.6, 4.55, 1.9, 0.95, "LCD 16x2", "I2C (0x27)", "inp", 9)
    arrow(ax, (6.1, 5.0), (5.5, 5.0), color="#6E7887", label="I2C", lpos=0.5, loff=(0, 0.04))

    # ---- Communication (top)
    ax.text(3.6, 10.3, "COMMUNICATION AND USER INTERFACES", fontsize=9, weight="bold", color="#1F3A5F")
    box(ax, 7.0, 7.35, 2.0, 0.95, "HC-05", "Bluetooth SPP", "com", 9.5)
    arrow(ax, (8.0, 6.5), (8.0, 7.35), both=True, color="#2E5C8A", label="Serial1 9600", lpos=0.5, loff=(0.62, -0.08))
    box(ax, 6.55, 8.75, 2.9, 1.0, "Android app", "Kotlin / Jetpack Compose", "com", 10)
    arrow(ax, (8.0, 8.3), (8.0, 8.75), both=True, color="#2E5C8A")
    box(ax, 3.6, 6.65, 2.1, 0.95, "PC dashboard", "Python, USB serial", "com", 9.5)
    arrow(ax, (5.7, 7.12), (6.4, 6.2), both=True, color="#2E5C8A", label="Serial0 9600", lpos=0.5, loff=(0.55, -0.1))
    box(ax, 3.6, 8.75, 2.2, 1.0, "Endoscope camera", "5 mm, USB-C (OTG)", "com", 9.5)
    arrow(ax, (5.8, 9.25), (6.55, 9.25), color="#2E5C8A", label="video", lpos=0.5, loff=(0, 0.04))
    box(ax, 9.65, 8.75, 1.2, 1.0, "AI service", "Gradio", "ai", 9)
    arrow(ax, (9.45, 9.25), (9.65, 9.25), both=True, color="#2E5C8A")

    fig.savefig(path, dpi=220, bbox_inches="tight", facecolor="white")

def ai_diagram(path):
    fig, ax = plt.subplots(figsize=(16, 3.2))
    ax.set_xlim(0, 16); ax.set_ylim(0, 3.2); ax.axis("off")
    steps = [("Capture", "endoscope camera,\nup to 5 standard views", "com"),
             ("Upload", "phone browser\n(Gradio web page)", "com"),
             ("Caries detector", "YOLO11, input 1024 px", "ai"),
             ("Risk levels", "low / medium / high\n(thresholds from val set)", "ai"),
             ("Region mapping", "view + box position\n-> 6 sextants", "ai"),
             ("Screening report", "annotated images,\ndental chart, summary", "act")]
    w, gap, x = 2.35, 0.32, 0.15
    for i, (t, s, k) in enumerate(steps):
        box(ax, x, 0.75, w, 1.7, t, s, k, 10.5)
        if i < len(steps) - 1:
            arrow(ax, (x + w, 1.6), (x + w + gap, 1.6), color="#2E5C8A")
        x += w + gap
    ax.text(0.15, 0.25, "Screening aid only. Every flagged region is confirmed by a dentist.", fontsize=8.5, style="italic", color="#3A4656")
    fig.savefig(path, dpi=220, bbox_inches="tight", facecolor="white")

system_diagram("block_diagram.png")
ai_diagram("ai_pipeline.png")
