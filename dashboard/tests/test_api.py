import pytest

from app import create_app, tank_alarms
from database import Database
from serial_manager import SerialManager


class FakeCamera:
    index, is_open = 0, False

    def detect(self, n):
        return [0, 1]

    def open(self, index=None):
        self.index = index if index is not None else self.index
        self.is_open = True
        return True

    def close(self):
        self.is_open = False

    def jpeg(self):
        return b"\xff\xd8fake\xff\xd9" if self.is_open else None


class FakeSerial(SerialManager):
    def __init__(self):
        super().__init__()
        self.sent = []

    def send(self, command):
        command = command.strip().upper()
        from serial_manager import is_valid_command
        if not is_valid_command(command):
            raise ValueError("Unsupported command")
        self.sent.append(command)


@pytest.fixture
def ctx(tmp_path):
    link, db, cam = FakeSerial(), Database(str(tmp_path / "kit.db")), FakeCamera()
    app = create_app(link, db, cam)
    app.testing = True
    return app.test_client(), link, db


def test_status_before_telemetry(ctx):
    client, *_ = ctx
    s = client.get("/api/status").get_json()
    assert s["connected"] is False and s["telemetry_fresh"] is False


def test_status_after_telemetry_is_fresh(ctx):
    client, link, _ = ctx
    link.handle_line("STAT,WATER=0,AIR=0,SUCTION=0,DRILL=0,LED=0,WATER_FLOAT=1,WASTE_FLOAT=1,PEDAL=0")
    s = client.get("/api/status").get_json()
    assert s["telemetry_fresh"] is True and s["water_tank"] is True


def test_command_is_sent_and_logged(ctx):
    client, link, db = ctx
    r = client.post("/api/command", json={"command": "s1"})
    assert r.status_code == 200 and link.sent == ["S1"]
    assert db.commands(1)[0]["result"] == "SENT"


def test_bad_command_is_rejected(ctx):
    client, link, db = ctx
    r = client.post("/api/command", json={"command": "D:300"})
    assert r.status_code == 400 and link.sent == []
    assert db.commands(1)[0]["result"].startswith("FAILED")


def test_connect_requires_port(ctx):
    client, *_ = ctx
    assert client.post("/api/connect", json={}).status_code == 400


def test_camera_flow(ctx):
    client, *_ = ctx
    assert client.get("/api/camera/detect").get_json()["cameras"] == [0, 1]
    assert client.get("/api/camera/frame").status_code == 404
    assert client.post("/api/camera/open", json={"index": 1}).get_json() == {"ok": True, "index": 1}
    assert client.get("/api/camera/frame").mimetype == "image/jpeg"


def test_history_and_events(ctx):
    client, _, db = ctx
    db.telemetry({"drill_pwm": 10})
    db.event("WARNING", "Water tank warning", "details")
    assert client.get("/api/history").get_json()[0]["drill_pwm"] == 10
    assert client.get("/api/events").get_json()[0]["level"] == "WARNING"


def test_tank_alarms_fire_only_on_change():
    assert tank_alarms({}, {"water_tank": False})[0][0] == "Water tank warning"
    assert tank_alarms({"water_tank": False}, {"water_tank": False}) == []
    assert tank_alarms({}, {"waste_tank": True})[0][0] == "Waste tank warning"
    assert tank_alarms({}, {"water_tank": True, "waste_tank": False}) == []
