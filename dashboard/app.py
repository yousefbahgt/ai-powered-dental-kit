"""Dental Kit Smart Control Center: local Flask dashboard for the Arduino Mega."""
import threading
import time
from datetime import datetime

from flask import Flask, Response, jsonify, render_template, request

import config
from camera import Camera
from database import Database
from serial_manager import SerialManager

# Tank states that raise a warning event: (field, label, warning value, details)
TANK_ALARMS = (
    ("water_tank", "Water tank warning", False, "Water tank is NOT FULL; water pump demand is interlocked."),
    ("waste_tank", "Waste tank warning", True, "Waste tank is FULL; suction output is interlocked."),
)


def tank_alarms(previous, current):
    """Return the warnings to log when a tank enters its warning state."""
    out = []
    for key, title, warn_value, details in TANK_ALARMS:
        if current.get(key) is warn_value and previous.get(key) is not warn_value:
            out.append((title, details))
    return out


def create_app(serial_link, db, camera):
    app = Flask(__name__)

    @app.route("/")
    def index():
        return render_template("index.html")

    # ---- status and serial ---------------------------------------------
    @app.get("/api/status")
    def api_status():
        s = serial_link.snapshot()
        fresh = False
        if s.get("last_seen"):
            age = (datetime.now() - datetime.fromisoformat(s["last_seen"])).total_seconds()
            fresh = age <= config.TELEMETRY_STALE_SECONDS
        s["telemetry_fresh"] = fresh
        return jsonify(s)

    @app.get("/api/ports")
    def api_ports():
        return jsonify(serial_link.ports())

    @app.post("/api/connect")
    def api_connect():
        port = (request.get_json(silent=True) or {}).get("port", "").strip()
        if not port:
            return jsonify(ok=False, error="Choose a COM port first"), 400
        try:
            serial_link.connect(port)
        except Exception as exc:  # pyserial raises several types depending on the OS
            db.event("ERROR", "Arduino connection failed", str(exc))
            return jsonify(ok=False, error=str(exc)), 500
        db.event("INFO", "Arduino connected", port)
        return jsonify(ok=True, port=port)

    @app.post("/api/disconnect")
    def api_disconnect():
        serial_link.disconnect()
        db.event("INFO", "Arduino disconnected")
        return jsonify(ok=True)

    @app.post("/api/command")
    def api_command():
        cmd = str((request.get_json(silent=True) or {}).get("command", "")).strip().upper()
        try:
            serial_link.send(cmd)
        except (ValueError, RuntimeError) as exc:
            db.command(cmd, "FAILED: " + str(exc))
            return jsonify(ok=False, error=str(exc)), 400
        db.command(cmd, "SENT")
        return jsonify(ok=True, command=cmd)

    # ---- stored data -----------------------------------------------------
    @app.get("/api/history")
    def api_history():
        return jsonify(db.history(config.HISTORY_LIMIT))

    @app.get("/api/events")
    def api_events():
        return jsonify(db.events(100))

    @app.get("/api/commands")
    def api_commands():
        return jsonify(db.commands(100))

    # ---- camera ----------------------------------------------------------
    @app.get("/api/camera/detect")
    def camera_detect():
        found = camera.detect(config.CAMERA_SCAN_MAX)
        return jsonify(cameras=found, current=camera.index, open=camera.is_open)

    @app.post("/api/camera/open")
    def camera_open():
        index = (request.get_json(silent=True) or {}).get("index")
        index = int(index) if index is not None else None
        if camera.open(index):
            db.event("INFO", "Camera opened", f"index {camera.index}")
            return jsonify(ok=True, index=camera.index)
        return jsonify(ok=False, error=f"Camera {camera.index} could not be opened. Check the USB cable and the camera index."), 400

    @app.post("/api/camera/close")
    def camera_close():
        camera.close()
        return jsonify(ok=True)

    @app.get("/api/camera/frame")
    def camera_frame():
        frame = camera.jpeg()
        if frame is None:
            return "Camera unavailable", 404
        return Response(frame, mimetype="image/jpeg")

    return app


def start_logger(serial_link, db, interval=1.0):
    """Store one telemetry sample per new status line and log tank warnings."""
    def run():
        last_saved, last_state = None, {}
        while True:
            s = serial_link.snapshot()
            if s.get("last_seen") and s["last_seen"] != last_saved:
                db.telemetry({k: s.get(k) for k in (
                    "water_tank", "waste_tank", "water_pump", "air_pump",
                    "suction", "curing_led", "foot_pedal", "drill_pwm")})
                last_saved = s["last_seen"]
            for title, details in tank_alarms(last_state, s):
                db.event("WARNING", title, details)
            last_state = {k: s.get(k) for k, *_ in TANK_ALARMS}
            time.sleep(interval)

    threading.Thread(target=run, daemon=True).start()


def main():
    serial_link = SerialManager(config.SERIAL_BAUD, config.SERIAL_TIMEOUT)
    db = Database(config.DATABASE_PATH)
    camera = Camera(config.CAMERA_INDEX)
    serial_link.start()
    start_logger(serial_link, db)
    if config.SERIAL_PORT:
        try:
            serial_link.connect(config.SERIAL_PORT)
            db.event("INFO", "Arduino connected", config.SERIAL_PORT)
        except Exception as exc:
            print("Auto-connect failed:", exc)
    app = create_app(serial_link, db, camera)
    print(f"Dental Kit Dashboard: http://{config.APP_HOST}:{config.APP_PORT}")
    app.run(host=config.APP_HOST, port=config.APP_PORT, debug=False, threaded=True)


if __name__ == "__main__":
    main()
