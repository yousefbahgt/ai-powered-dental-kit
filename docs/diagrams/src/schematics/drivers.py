"""Sheet 2: low-side MOSFET stages for the five 12 V loads."""
import schemdraw
import schemdraw.elements as elm

NAVY = "#1F3A5F"
STEEL = "#2E5C8A"
schemdraw.config(fontsize=15, font="DejaVu Sans", lw=1.4)

CH = [  # label, pin, kind
    ("Water pump", "D5", "motor", True),
    ("Air pump", "D6", "motor", True),
    ("Vacuum pump", "D3", "motor", True),
    ("Micromotor", "D11 (PWM)", "motor", False),
    ("3 W blue LED", "D9", "led", False),
]
DX = 7.2
TOP = 11.0
BOT = 0.0

with schemdraw.Drawing(file="s2_raw.png", dpi=200, show=False) as d:
    d.config(unit=2.0)
    W = DX * (len(CH) - 1)
    d += elm.Line().at((-1.2, TOP)).to((W + 2.2, TOP)).color("#B23A3A")
    d += elm.Label().at((-1.5, TOP + 1.5)).label("+12 V bus (after fuse, main switch and E-stop)", halign="left", fontsize=14, color="#B23A3A")
    d += elm.Line().at((-2.0, BOT)).to((W + 2.2, BOT))
    d += elm.Ground().at((W + 2.2, BOT))
    d += elm.Label().at((W - 3.5, BOT - 0.55)).label("Common GND (12 V supply and Arduino)", fontsize=14)

    for i, (name, pin, kind, has_sw) in enumerate(CH):
        x = i * DX
        d += elm.Dot().at((x, TOP))
        d += elm.Label().at((x + 0.4, TOP + 0.75)).label(name, fontsize=15, color=NAVY, halign="center")
        if has_sw:
            d += elm.Switch().down(1.6).at((x, TOP)).label("pump\nswitch", loc="bottom", fontsize=13)
        else:
            d += elm.Line().down(1.6).at((x, TOP))
        top_load = d.here
        if kind == "motor":
            d += elm.Motor().down(2.6).label("M" + str(i + 1), loc="top", fontsize=13)
            bot_load = d.here
            # flyback diode across the motor, cathode to +12 V
            d += elm.Line().right(1.4).at(bot_load)
            d += elm.Diode().up().toy(top_load).label("1N4007", loc="bottom", fontsize=12)
            d += elm.Line().left(1.4)
        else:
            d += elm.Resistor().down(1.3).label("R_LIM /\ndriver", loc="bottom", fontsize=13)
            d += elm.LED().down(1.3)
            bot_load = d.here
        d += elm.Dot().at(bot_load)
        fet = elm.NFet(bulk=False).theta(0).reverse().anchor("drain").at((x, bot_load[1] - 0.8))
        d += elm.Line().at(bot_load).to((x, bot_load[1] - 0.8))
        d += fet
        d += elm.Line().at(fet.source).toy(BOT)
        d += elm.Dot()
        # gate resistor and pull-down
        d += elm.Line().left(0.7).at(fet.gate)
        tap = d.here
        d += elm.Dot()
        d += elm.Resistor().left(1.6).label("R_G", fontsize=13)
        d += elm.Line().left(0.4)
        d += elm.Label().label(pin, loc="left", fontsize=14, color=STEEL)
        d += elm.Resistor().down().at(tap).toy(BOT).label("R_PD", loc="bottom", fontsize=13)
        d += elm.Dot()
        d += elm.Label().at((x + 0.8, fet.drain[1] + 0.2)).label("Q" + str(i + 1), fontsize=14, color=NAVY)
