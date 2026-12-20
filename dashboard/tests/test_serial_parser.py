import pytest

from serial_manager import SerialManager, is_valid_command, parse_status_line

LINE = "STAT,WATER=1,AIR=0,SUCTION=1,DRILL=120,LED=0,WATER_FLOAT=1,WASTE_FLOAT=0,PEDAL=1"


def test_parses_firmware_status_line():
    s = parse_status_line(LINE)
    assert s == {
        "water_pump": True, "air_pump": False, "suction": True, "drill_pwm": 120,
        "curing_led": False, "water_tank": True, "waste_tank": True, "foot_pedal": True,
    }


def test_waste_float_is_inverted():
    assert parse_status_line("STAT,WASTE_FLOAT=1")["waste_tank"] is False
    assert parse_status_line("STAT,WASTE_FLOAT=0")["waste_tank"] is True


def test_drill_is_clamped():
    assert parse_status_line("STAT,DRILL=999")["drill_pwm"] == 255


@pytest.mark.parametrize("line", ["", "DENTAL UNIT READY - USB DASHBOARD", "STAT", "STAT,WATER=maybe", "{bad json"])
def test_non_status_lines_return_none(line):
    assert parse_status_line(line) is None


def test_json_status_is_accepted():
    assert parse_status_line('{"water": 1, "drill": 50}') == {"water_pump": True, "drill_pwm": 50}


@pytest.mark.parametrize("cmd", ["W1", "OFF", "H", "D:0", "D:9", "D:99", "D:255"])
def test_valid_commands(cmd):
    assert is_valid_command(cmd)


@pytest.mark.parametrize("cmd", ["", "w1", "D:256", "D:-1", "D:007", "X1", "W1\nOFF"])
def test_invalid_commands(cmd):
    assert not is_valid_command(cmd)


def test_handle_line_updates_state_only_for_status():
    link = SerialManager()
    link.handle_line("DENTAL UNIT READY - USB DASHBOARD")
    snap = link.snapshot()
    assert snap["last_seen"] is None and snap["last_message"].startswith("DENTAL")
    link.handle_line(LINE)
    snap = link.snapshot()
    assert snap["last_seen"] is not None and snap["drill_pwm"] == 120 and snap["messages_received"] == 1


def test_send_without_connection_raises():
    with pytest.raises(RuntimeError):
        SerialManager().send("W1")
    with pytest.raises(ValueError):
        SerialManager().send("RM -RF")
