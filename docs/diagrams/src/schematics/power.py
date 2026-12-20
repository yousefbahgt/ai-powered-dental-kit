"""Sheet 3: mains to 12 V bus, protection chain and common ground."""
import schemdraw
import schemdraw.elements as elm
from schemdraw.elements import IcPin

NAVY = "#1F3A5F"
GREY = "#6E7887"
RED = "#B23A3A"
STEEL = "#2E5C8A"
schemdraw.config(fontsize=15, font="DejaVu Sans", lw=1.4)

with schemdraw.Drawing(file="s3_raw.png", dpi=200, show=False) as d:
    d.config(unit=2.2)
    psu = elm.Ic(pins=[IcPin(name="N", side="left"), IcPin(name="L", side="left"),
                       IcPin(name="-V", anchorname="VN", side="right"), IcPin(name="+V", anchorname="VP", side="right")],
                 edgepadW=3.2, edgepadH=0.8, pinspacing=1.6, leadlen=0.8, label="PS1  SMPS\n12 V / 20 A", lblsize=16, color=NAVY).right().at((0, 0))
    d += psu
    # mains
    d += elm.Line().left(1.2).at(psu.L)
    d += elm.Label().label("AC mains (L)", loc="left", fontsize=14)
    d += elm.Line().left(1.2).at(psu.N)
    d += elm.Label().label("AC mains (N)", loc="left", fontsize=14)

    # +12 V path: fuse, main switch, E-stop (normally closed)
    d += elm.Line().right(0.6).at(psu.VP)
    d += elm.Fuse().right(2.6).label("F1\nFuse", fontsize=14)
    d += elm.Line().right(1.2)
    d += elm.Switch().right(2.6).label("SW1\nMain switch", fontsize=14)
    d += elm.Line().right(1.2)
    d += elm.Button(nc=True).right(2.6).label("SW2\nE-stop (NC)", fontsize=14)
    d += elm.Line().right(0.8).color(RED)
    bus = d.here
    d += elm.Dot()
    d += elm.Label().at((bus[0] + 0.1, bus[1] + 0.55)).label("+12 V bus", fontsize=15, color=RED, halign="left")

    # loads block
    loads = elm.Ic(pins=[IcPin(name="GND", anchorname="G", side="left"), IcPin(name="+12 V", anchorname="P", side="left"),
                         IcPin(name="gates", anchorname="IN", side="bottom")],
                   edgepadW=4.6, edgepadH=0.9, pinspacing=1.6, leadlen=0.7,
                   label="Q1 to Q5 driver stages\n(sheet 2)", lblsize=14, color=NAVY).right()
    d += loads.anchor("P").at((bus[0] + 3.0, bus[1]))
    d += elm.Line().at(bus).to(loads.P).color(RED)

    # ground return
    d += elm.Line().right(0.6).at(psu.VN)
    gnode = d.here
    d += elm.Dot()
    d += elm.Wire("-|").at(gnode).to(loads.G) if abs(loads.G[1] - gnode[1]) > 1e-6 else elm.Line().at(gnode).to(loads.G)
    d += elm.Line().down(1.0).at(gnode)
    star = d.here
    d += elm.Dot()
    d += elm.Line().left(0.9).at(star)
    d += elm.Ground()
    d += elm.Label().at((star[0] + 0.3, star[1] + 0.2)).label("single common ground point", fontsize=13, color=GREY, halign="left")

    # logic supply from USB
    mega = elm.Ic(pins=[IcPin(name="5V", side="left"), IcPin(name="GND", side="left"), IcPin(name="", anchorname="OUT", side="right")],
                  edgepadW=4.2, edgepadH=0.7, pinspacing=1.4, leadlen=0.7,
                  label="Arduino Mega\n+ HC-05 + LCD", lblsize=15, color=NAVY).right()
    d += mega.anchor("GND").at((star[0] + 3.5, star[1] - 2.6))
    d += elm.Wire("|-").at(star).to(mega.GND)
    d += elm.Line().left(1.6).at(getattr(mega, "5V"))
    d += elm.Label().label("+5 V USB (PC or adapter)", loc="left", fontsize=14, color=STEEL)
    d += elm.Wire("-|", arrow="->").at(mega.OUT).to(loads.IN).color(STEEL)
    d += elm.Label().at((mega.OUT[0] + 0.3, mega.OUT[1] + 0.35)).label("gate signals", fontsize=13, color=STEEL, halign="left")
