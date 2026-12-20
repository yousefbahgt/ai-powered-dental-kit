"""Runtime settings. Every value can be overridden with an environment variable."""
import os

APP_HOST = os.getenv("DENTAL_HOST", "127.0.0.1")
APP_PORT = int(os.getenv("DENTAL_PORT", "5000"))

SERIAL_PORT = os.getenv("DENTAL_COM_PORT", "")          # e.g. COM3; empty = choose in the UI
SERIAL_BAUD = int(os.getenv("DENTAL_BAUD", "9600"))
SERIAL_TIMEOUT = float(os.getenv("DENTAL_SERIAL_TIMEOUT", "0.25"))

DATABASE_PATH = os.getenv("DENTAL_DB", "data/dental_kit.db")

CAMERA_INDEX = int(os.getenv("DENTAL_CAMERA_INDEX", "0"))
CAMERA_SCAN_MAX = int(os.getenv("DENTAL_CAMERA_SCAN_MAX", "5"))  # indices probed by "Detect"

TELEMETRY_STALE_SECONDS = 4   # status older than this is shown as stale
HISTORY_LIMIT = 120           # samples returned to the history chart
