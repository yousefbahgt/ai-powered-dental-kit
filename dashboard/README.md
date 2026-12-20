# PC dashboard: Dental Kit Smart Control Center

A local web dashboard for the kit. A small Flask server talks to the Arduino Mega over USB, stores telemetry and events in SQLite, streams the USB endoscope through OpenCV, and serves a single-page interface at `http://127.0.0.1:5000`.

![Overview](../docs/images/dashboard/pc_overview.jpg)

## Run (Windows)

Double-click `start_dashboard.bat`. On the first run it creates a virtual environment and installs the requirements, then opens the browser.

Or by hand:

```bat
cd dashboard
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Linux / macOS: the same with `python3 -m venv .venv` and `source .venv/bin/activate`.

Then open `http://127.0.0.1:5000`, pick the Mega's COM port and press **Connect**. Close the Arduino Serial Monitor first, because only one program can hold the port.

## Pages

| Page | Content |
| --- | --- |
| Overview | Controller online / offline, both tank states, number of active outputs |
| Tank Monitoring | Float-switch feedback for both tanks (full / not full, not a percentage) |
| Pumps & Actuators | ON / OFF for water, air, suction and the combined water + air command |
| Hand Tools | Micromotor PWM slider, curing LED start / stop (the 20 s timer runs in the firmware), foot pedal state |
| Camera | Detect the connected cameras, pick the endoscope index, open and close the stream |
| Alarms & Events | Connection events and tank warnings stored in SQLite |
| History & Reports | Micromotor PWM chart and the latest telemetry samples |
| Settings | Serial configuration and the command set |

| Hand tools | Camera |
| --- | --- |
| ![](../docs/images/dashboard/pc_tools.jpg) | ![](../docs/images/dashboard/pc_camera.jpg) |

| Alarms & events | History |
| --- | --- |
| ![](../docs/images/dashboard/pc_alarms.jpg) | ![](../docs/images/dashboard/pc_history.jpg) |

## Architecture

![Dashboard architecture](../docs/diagrams/pcdash.png)

| File | Role |
| --- | --- |
| `app.py` | Flask routes, background logger (one sample per new status line, tank warnings on state change) |
| `serial_manager.py` | Serial port handling, reader thread, `STAT` parser, command validation |
| `database.py` | SQLite tables: `telemetry`, `events`, `commands` |
| `camera.py` | OpenCV capture, camera detection, JPEG frames (DirectShow on Windows) |
| `config.py` | Settings, all overridable with environment variables |
| `templates/`, `static/` | Interface (HTML, CSS, JavaScript, Chart.js) |

### REST API

| Method | Route | Purpose |
| --- | --- | --- |
| GET | `/api/status` | Latest parsed state, connection and freshness |
| GET | `/api/ports` | Available serial ports |
| POST | `/api/connect` | `{"port": "COM3"}` |
| POST | `/api/disconnect` | Close the port |
| POST | `/api/command` | `{"command": "S1"}`; only the protocol commands are accepted |
| GET | `/api/history` | Recent telemetry samples |
| GET | `/api/events` | Recent events |
| GET | `/api/commands` | Recent commands and their result |
| GET | `/api/camera/detect` | Camera indices that deliver a frame |
| POST | `/api/camera/open` | `{"index": 1}` |
| POST | `/api/camera/close` | Release the camera |
| GET | `/api/camera/frame` | One JPEG frame |

## Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `DENTAL_COM_PORT` | empty | Connect to this port at start-up (e.g. `COM3`) |
| `DENTAL_BAUD` | `9600` | Serial baud rate |
| `DENTAL_DB` | `data/dental_kit.db` | SQLite file |
| `DENTAL_CAMERA_INDEX` | `0` | Default camera index |
| `DENTAL_CAMERA_SCAN_MAX` | `5` | Indices probed by **Detect** |
| `DENTAL_HOST` / `DENTAL_PORT` | `127.0.0.1` / `5000` | Web server address |

## Tests

```bash
pip install -r requirements.txt pytest
pytest -q tests
```

The tests cover the status parser, command validation, the API routes (with a fake serial link and camera) and the tank warning logic.

## Safety note

The dashboard is an interface, not a safety controller. The tank interlocks, the curing timer and the emergency stop live in the firmware and the hardware, and they work whether or not the dashboard is running.
