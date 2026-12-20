#!/usr/bin/env python3
"""Small command-line client for the AI-Powered Dental Kit.

Talks to the Arduino Mega over USB with the same text protocol as the app and
the dashboard (see docs/protocol.md). Useful for bench tests and debugging.

Examples:
    python tools/kitctl.py --port COM3 status
    python tools/kitctl.py --port /dev/ttyACM0 send S1
    python tools/kitctl.py --port COM3 monitor
"""
from __future__ import annotations

import argparse
import sys
import time

FIELDS_BOOL = ("WATER", "AIR", "SUCTION", "LED", "WATER_FLOAT", "WASTE_FLOAT", "PEDAL")
VALID = {"W1", "W0", "A1", "A0", "B1", "B0", "S1", "S0", "L1", "L0", "OFF", "Q", "H"}


def parse_stat(line: str) -> dict | None:
    """Parse one STAT line into a dict. Returns None for anything else.

    WASTE_FLOAT keeps the firmware convention (0 = waste tank full); the parsed
    dict also exposes plain booleans `water_tank_full` and `waste_tank_full`.
    """
    line = line.strip()
    if not line.startswith("STAT,"):
        return None
    out: dict = {}
    for part in line.split(",")[1:]:
        if "=" not in part:
            return None
        key, value = part.split("=", 1)
        if not value.lstrip("-").isdigit():
            return None
        out[key] = int(value)
    if "DRILL" not in out or any(k not in out for k in FIELDS_BOOL):
        return None
    out["water_tank_full"] = out["WATER_FLOAT"] == 1
    out["waste_tank_full"] = out["WASTE_FLOAT"] == 0
    return out


def normalize_command(cmd: str) -> str:
    """Upper-case and validate a command before it is sent."""
    c = cmd.strip().upper()
    if c in VALID:
        return c
    if c.startswith("D:") and c[2:].isdigit() and 0 <= int(c[2:]) <= 255:
        return c
    raise ValueError(f"unknown command: {cmd!r}")


def _onoff(v) -> str:
    return "ON " if v else "off"


def describe(s: dict) -> str:
    onoff = _onoff
    return (f"water {onoff(s['WATER'])} | air {onoff(s['AIR'])} | suction {onoff(s['SUCTION'])} | "
            f"LED {onoff(s['LED'])} | motor {s['DRILL']:3d}/255 | "
            f"clean tank {'full' if s['water_tank_full'] else 'LOW'} | "
            f"waste tank {'FULL' if s['waste_tank_full'] else 'ok'} | pedal {onoff(s['PEDAL'])}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", required=True, help="serial port, e.g. COM3 or /dev/ttyACM0")
    ap.add_argument("--baud", type=int, default=9600)
    sub = ap.add_subparsers(dest="action", required=True)
    sub.add_parser("status", help="print one status line")
    p = sub.add_parser("send", help="send one command and print the reply")
    p.add_argument("command")
    sub.add_parser("monitor", help="print every status line until Ctrl+C")
    args = ap.parse_args(argv)

    import serial  # pyserial, imported here so the parser can be tested without it

    with serial.Serial(args.port, args.baud, timeout=2) as ser:
        time.sleep(2.0)  # the Mega resets when the port opens
        ser.reset_input_buffer()
        if args.action in ("status", "send"):
            cmd = "H" if args.action == "status" else normalize_command(args.command)
            ser.write((cmd + "\n").encode())
            deadline = time.time() + 3
            while time.time() < deadline:
                s = parse_stat(ser.readline().decode(errors="ignore"))
                if s:
                    print(describe(s))
                    return 0
            print("no status reply", file=sys.stderr)
            return 1
        try:
            while True:
                s = parse_stat(ser.readline().decode(errors="ignore"))
                if s:
                    print(time.strftime("%H:%M:%S"), describe(s))
        except KeyboardInterrupt:
            return 0


if __name__ == "__main__":
    sys.exit(main())
