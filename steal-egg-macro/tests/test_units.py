"""작은 부품들(설정, 이동 계산, 타이머, 키 변환, ADB 파싱) 테스트."""

from __future__ import annotations

import ctypes
import socket
import struct
import threading
from pathlib import Path

import numpy as np
import pytest

from macro import winapi
from macro.config import ConfigError, load_profile, parse_profile
from macro.controllers.adb import MonkeyDriver, parse_raw_screencap
from macro.keys import android_keycode
from macro.navigation import Patrol, Steering, keys_to_vector, pick_target, vector_to_keys
from macro.scheduler import IntervalTimer
from macro.vision import Detection

from conftest import FakeClock


# ---- 설정 ----
def test_profiles_load():
    for name in ("chrome", "ldplayer"):
        p = load_profile(name)
        assert p.combat.slots == ["1", "3", "4", "5", "6", "7", "8", "9", "0"]
        assert {m.name for m in p.monsters} >= {"golem"}
        assert p.exchange.interval_minutes == 120


def test_unknown_setting_is_reported():
    with pytest.raises(ConfigError, match="swich_delay"):
        parse_profile({"combat": {"swich_delay": 0.1}}, Path("x.toml"))


def test_bad_step_is_reported():
    raw = {"exchange": {"enabled": True, "steps": [{"action": "jump"}]}}
    with pytest.raises(ConfigError, match="jump"):
        parse_profile(raw, Path("x.toml"))


def test_adb_tap_mode_needs_every_slot():
    raw = {"backend": {"type": "adb", "hotbar_taps": {"1": [0.3, 0.9]}}, "combat": {"slots": ["1", "3"]}}
    with pytest.raises(ConfigError, match='"3"'):
        parse_profile(raw, Path("x.toml"))


def test_disabled_monster_is_dropped():
    raw = {"monsters": [{"name": "a", "templates": ["a.png"]}, {"name": "b", "enabled": False}]}
    assert [m.name for m in parse_profile(raw, Path("x.toml")).monsters] == ["a"]


# ---- 이동 ----
@pytest.mark.parametrize("keys", ["w", "a", "s", "d", "wd", "wa", "sd", "sa"])
def test_keys_vector_roundtrip(keys):
    assert sorted(vector_to_keys(keys_to_vector(keys))) == sorted(keys)


def test_keys_vector_rejects_bad():
    with pytest.raises(ValueError):
        keys_to_vector("ws")
    with pytest.raises(ValueError):
        keys_to_vector("x")


def test_steering_and_patrol():
    s = Steering([0.5, 0.5], 0.1)
    vec, dist = s.plan(Detection("m", 0.5, 0.1, 0, 0, 1))
    assert vec == pytest.approx((0, -1)) and dist == pytest.approx(0.4)
    assert s.plan(Detection("m", 0.52, 0.5, 0, 0, 1))[0] is None
    p = Patrol([{"keys": "w", "seconds": 1}, {"keys": "s", "seconds": 2}])
    assert [p.next()[1] for _ in range(3)] == [1, 2, 1]


def test_pick_target_ignored_and_priority():
    a = Detection("a", 0.5, 0.5, 0, 0, 1)
    b = Detection("b", 0.9, 0.9, 0, 0, 1)
    assert pick_target([a, b], {"a": 1, "b": 2}, (0.5, 0.5)) is b
    assert pick_target([a, b], {"a": 1, "b": 2}, (0.5, 0.5), ignored={"b"}) is a
    assert pick_target([], {}, (0.5, 0.5)) is None


# ---- 타이머 ----
def test_interval_timer_persists(tmp_path):
    clock = FakeClock()
    state = tmp_path / "state.json"
    t = IntervalTimer(7200, state, clock=clock)
    assert not t.due()
    clock.sleep(7200)
    assert t.due()
    t.mark_done()
    clock.sleep(3600)
    # 매크로를 껐다 켜도 마지막 교환 시각부터 2시간
    t2 = IntervalTimer(7200, state, clock=clock)
    assert t2.remaining() == pytest.approx(3600)
    assert IntervalTimer(7200, state, run_on_start=True, clock=clock).due()


# ---- 키 / 윈도우 구조체 ----
def test_input_struct_matches_windows_x64():
    if ctypes.sizeof(ctypes.c_void_p) == 8:
        assert ctypes.sizeof(winapi.INPUT) == 40
    inp = winapi.keyboard_input("W", up=True)
    assert inp.type == winapi.INPUT_KEYBOARD and inp.ki.wScan == 0x11
    assert inp.ki.dwFlags == winapi.KEYEVENTF_SCANCODE | winapi.KEYEVENTF_KEYUP
    assert winapi.keyboard_input("up", up=False).ki.dwFlags & winapi.KEYEVENTF_EXTENDEDKEY
    assert winapi.vk_code("F8") == 0x77


def test_android_keycodes():
    assert android_keycode("1") == "KEYCODE_1"
    assert android_keycode("E") == "KEYCODE_E"
    assert android_keycode("esc") == "KEYCODE_ESCAPE"
    with pytest.raises(KeyError):
        android_keycode("?")


# ---- ADB ----
@pytest.mark.parametrize("header_extra", [b"", b"\x00\x00\x00\x00"])
def test_parse_raw_screencap(header_extra):
    w, h = 3, 2
    rgba = np.zeros((h, w, 4), np.uint8)
    rgba[0, 0] = (255, 0, 0, 255)  # 빨강
    data = struct.pack("<III", w, h, 1) + header_extra + rgba.tobytes()
    img = parse_raw_screencap(data)
    assert img.shape == (2, 3, 3)
    assert tuple(img[0, 0]) == (0, 0, 255)  # BGR 로 바뀜


def test_monkey_driver_protocol():
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    received: list[str] = []

    def serve():
        conn, _ = server.accept()
        buf = b""
        while True:
            chunk = conn.recv(1024)
            if not chunk:
                break
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                received.append(line.decode())
                conn.sendall(b"OK\n")
        conn.close()

    threading.Thread(target=serve, daemon=True).start()
    drv = MonkeyDriver(["adb"], server.getsockname()[1])
    drv._sock = socket.create_connection(server.getsockname())
    drv.tap(10, 20, 0)
    drv.press("KEYCODE_1")
    drv.hold_drag(100, 100, 150, 100, 0.1)
    drv._close_socket()
    server.close()
    assert received[:3] == ["touch down 10 20", "touch up 10 20", "press KEYCODE_1"]
    assert received[3] == "touch down 100 100" and received[-1] == "touch up 150 100"
    assert any(r.startswith("touch move 150 100") for r in received)
