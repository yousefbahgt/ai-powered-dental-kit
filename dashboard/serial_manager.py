"""USB serial link to the Arduino Mega.

A background thread reads the STAT lines sent by the firmware (see docs/protocol.md)
and keeps the latest parsed state. Commands are validated before they are written.
"""
import json
import re
import threading
import time
from datetime import datetime

import serial
from serial.tools import list_ports

COMMANDS = {"W1", "W0", "A1", "A0", "B1", "B0", "S1", "S0", "L1", "L0", "OFF", "Q", "H"}
DRILL_RE = re.compile(r"D:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)")

# firmware field -> dashboard field
FIELDS = {
    "WATER": "water_pump",
    "AIR": "air_pump",
    "SUCTION": "suction",
    "DRILL": "drill_pwm",
    "LED": "curing_led",
    "WATER_FLOAT": "water_tank",   # True = clean-water tank full
    "WASTE_FLOAT": "waste_tank",   # True = waste tank full (firmware sends 0 for full)
    "PEDAL": "foot_pedal",
}


def is_valid_command(command: str) -> bool:
    return command in COMMANDS or bool(DRILL_RE.fullmatch(command))


def _to_bool(value):
    s = str(value).strip().upper()
    if s in ("1", "TRUE", "ON", "HIGH"):
        return True
    if s in ("0", "FALSE", "OFF", "LOW"):
        return False
    return None


def parse_status_line(line: str):
    """Turn one line from the Mega into a dict of dashboard fields.

    Returns None for empty lines and for anything that is not a status line.
    Accepts the firmware format `STAT,KEY=value,...` and a JSON object.
    """
    line = line.strip()
    if not line:
        return None
    if line.startswith("{"):
        try:
            pairs = {str(k).upper(): v for k, v in json.loads(line).items()}
        except ValueError:
            return None
    elif line.upper().startswith("STAT"):
        pairs = {k.upper(): v for k, v in re.findall(r"([A-Za-z_]+)\s*=\s*([^,\s]+)", line)}
    else:
        return None

    result = {}
    for source, target in FIELDS.items():
        if source not in pairs:
            continue
        raw = pairs[source]
        if source == "DRILL":
            try:
                result[target] = max(0, min(255, int(raw)))
            except (TypeError, ValueError):
                continue
        else:
            value = _to_bool(raw)
            if value is None:
                continue
            result[target] = (not value) if source == "WASTE_FLOAT" else value
    return result or None


class SerialManager:
    def __init__(self, baud=9600, timeout=0.25):
        self.baud = baud
        self.timeout = timeout
        self.ser = None
        self.lock = threading.RLock()
        self.status = {
            "connected": False, "port": None, "last_seen": None,
            "water_tank": None, "waste_tank": None, "water_pump": None, "air_pump": None,
            "suction": None, "curing_led": None, "foot_pedal": None, "drill_pwm": None,
            "last_message": "Waiting for Mega telemetry", "messages_received": 0, "errors": [],
        }
        self.running = False
        self._thread = None

    # ---- connection ---------------------------------------------------
    @staticmethod
    def ports():
        return [{"device": p.device, "description": p.description, "hwid": p.hwid}
                for p in list_ports.comports()]

    def start(self):
        if self._thread is None:
            self.running = True
            self._thread = threading.Thread(target=self._reader, daemon=True)
            self._thread.start()

    def connect(self, port):
        with self.lock:
            self.disconnect()
            self.ser = serial.Serial(port, self.baud, timeout=self.timeout, write_timeout=1)
            time.sleep(2)  # the Mega resets when the port opens
            self.status.update(connected=True, port=port, last_message="USB serial connected")
        self.send("Q")

    def disconnect(self):
        with self.lock:
            if self.ser:
                try:
                    self.ser.close()
                except serial.SerialException:
                    pass
            self.ser = None
            self.status.update(connected=False, port=None, last_message="Disconnected")

    def send(self, command):
        command = str(command).strip().upper()
        if not is_valid_command(command):
            raise ValueError(f"Unsupported command: {command}")
        with self.lock:
            if not self.ser or not self.ser.is_open:
                raise RuntimeError("Arduino Mega is not connected")
            self.ser.write((command + "\n").encode("ascii"))
            self.ser.flush()

    # ---- reading ------------------------------------------------------
    def handle_line(self, line):
        """Update the shared state from one received line (also used by tests)."""
        parsed = parse_status_line(line)
        with self.lock:
            self.status["last_message"] = line
            if parsed:
                self.status["last_seen"] = datetime.now().isoformat(timespec="seconds")
                self.status["messages_received"] += 1
                self.status.update(parsed)

    def _reader(self):
        while self.running:
            try:
                with self.lock:
                    ser = self.ser
                if ser and ser.is_open and ser.in_waiting:
                    line = ser.readline().decode("utf-8", errors="replace").strip()
                    if line:
                        self.handle_line(line)
                else:
                    time.sleep(0.04)
            except (serial.SerialException, OSError) as exc:
                with self.lock:
                    self.status["errors"] = (self.status["errors"] + [str(exc)])[-10:]
                time.sleep(0.3)

    def snapshot(self):
        with self.lock:
            s = dict(self.status)
            s["connected"] = bool(self.ser and self.ser.is_open)
        return s

    def shutdown(self):
        self.running = False
        self.disconnect()
