"""LD플레이어(안드로이드) 방식 — ADB 로 터치/키 입력을 보내고 화면을 가져옵니다.

장점: LD플레이어 창이 뒤에 있어도(다른 창을 써도) 동작 → PC 로블록스와 '동시에' 돌릴 수 있음.

입력 드라이버 두 가지:
  monkey : 안드로이드 기본 도구 monkey 를 '명령 서버'로 띄워 소켓으로 명령 → 매우 빠름(권장)
  input  : 'adb shell input tap ...' 을 매번 실행 → 단순하지만 한 번에 0.1~0.3초씩 걸려 느림

(부가설명 : ADB = Android Debug Bridge. PC 에서 안드로이드 기기(에뮬레이터 포함)를 조종하는 공식 도구.
 LD플레이어 설치 폴더에 adb.exe 가 들어 있습니다.)
"""

from __future__ import annotations

import logging
import socket
import struct
import subprocess
import time
from typing import Sequence

import cv2
import numpy as np

from ..keys import android_keycode
from .base import Controller, ControllerError

log = logging.getLogger(__name__)


def parse_raw_screencap(data: bytes) -> np.ndarray:
    """'screencap'(PNG 아님) 원본 바이트 → BGR 이미지.

    형식: [너비 4바이트][높이 4바이트][픽셀형식 4바이트](+ 안드로이드 12 이상은 색공간 4바이트) + 픽셀들(RGBA)
    PNG 로 압축하지 않아서 에뮬레이터에서는 훨씬 빠릅니다.
    """
    if len(data) < 16:
        raise ControllerError("화면 캡처 데이터가 너무 짧습니다 (LD플레이어가 켜져 있나요?)")
    # (부가설명 : struct.unpack_from("<III") = 리틀엔디안 32비트 부호없는 정수 3개를 바이트에서 꺼내기)
    w, h, fmt = struct.unpack_from("<III", data, 0)
    pixels = w * h * 4
    header = len(data) - pixels
    if w == 0 or h == 0 or header not in (12, 16):
        raise ControllerError(f"알 수 없는 화면 캡처 형식입니다 (w={w}, h={h}, 크기={len(data)})")
    arr = np.frombuffer(data, dtype=np.uint8, count=pixels, offset=header).reshape(h, w, 4)
    code = cv2.COLOR_BGRA2BGR if fmt == 5 else cv2.COLOR_RGBA2BGR  # 5 = BGRA_8888, 1 = RGBA_8888
    return cv2.cvtColor(arr, code)


class InputDriver:
    """adb shell input 명령 사용 (느림, 단순)."""

    def __init__(self, shell):
        self._shell = shell  # (부가설명 : 함수를 변수처럼 받아서 저장 — 파이썬에선 함수도 '값' 입니다)

    def start(self) -> None:
        pass

    def tap(self, x: int, y: int, hold: float) -> None:
        self._shell(f"input tap {x} {y}")

    def hold_drag(self, x1: int, y1: int, x2: int, y2: int, seconds: float) -> None:
        self._shell(f"input swipe {x1} {y1} {x2} {y2} {int(seconds * 1000)}")

    def press(self, code: str) -> None:
        self._shell(f"input keyevent {code}")

    def key_down(self, code: str) -> None:
        self.press(code)  # input 명령은 '누르고 있기'를 못 해서 한 번 누르기로 대신

    def key_up(self, code: str) -> None:
        pass

    def close(self) -> None:
        pass


class MonkeyDriver:
    """monkey --port 명령 서버 사용 (빠름).

    명령 예: "touch down 100 200", "touch move 120 200", "touch up 120 200", "press KEYCODE_1"
    한 줄 보내면 "OK" 한 줄이 돌아옵니다.
    """

    def __init__(self, adb_base: list[str], port: int):
        self._adb_base = adb_base
        self._port = port
        self._proc: subprocess.Popen | None = None
        self._sock: socket.socket | None = None
        self._buf = b""

    def start(self) -> None:
        self.close()
        # 기기 안에서 monkey 서버 실행 (백그라운드로 계속 살아 있음)
        self._proc = subprocess.Popen(self._adb_base + ["shell", "monkey", "--port", str(self._port)],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        # PC 의 port 번 포트 → 기기의 port 번 포트로 연결해 주는 '포트 포워딩'
        subprocess.run(self._adb_base + ["forward", f"tcp:{self._port}", f"tcp:{self._port}"],
                       capture_output=True, timeout=10, check=False)
        deadline = time.monotonic() + 12
        last_err: Exception | None = None
        while time.monotonic() < deadline:
            try:
                self._sock = socket.create_connection(("127.0.0.1", self._port), timeout=3)
                self._buf = b""
                self.send("wake")  # 응답이 오면 서버가 준비된 것
                return
            except (OSError, ControllerError) as exc:
                last_err = exc
                self._close_socket()
                time.sleep(0.5)
        raise ControllerError(f"monkey 서버에 연결하지 못했습니다: {last_err}  "
                              "(backend.input_driver 를 \"input\" 으로 바꿔 보세요)")

    def _readline(self) -> bytes:
        while b"\n" not in self._buf:
            chunk = self._sock.recv(4096)
            if not chunk:
                raise ControllerError("monkey 연결이 끊어졌습니다")
            self._buf += chunk
        line, self._buf = self._buf.split(b"\n", 1)
        return line.strip()

    def send(self, cmd: str) -> str:
        if self._sock is None:
            raise ControllerError("monkey 가 시작되지 않았습니다")
        try:
            self._sock.sendall((cmd + "\n").encode("ascii"))
            reply = self._readline().decode("ascii", "replace")
        except OSError as exc:
            raise ControllerError(f"monkey 통신 오류: {exc}") from exc
        if not reply.startswith("OK"):
            raise ControllerError(f"monkey 명령 실패: {cmd!r} → {reply!r}")
        return reply

    def tap(self, x: int, y: int, hold: float) -> None:
        self.send(f"touch down {x} {y}")
        time.sleep(hold)
        self.send(f"touch up {x} {y}")

    def hold_drag(self, x1: int, y1: int, x2: int, y2: int, seconds: float) -> None:
        """조이스틱처럼: 누르고 → 목표 방향으로 살짝 끌고 → seconds 동안 유지 → 뗌."""
        self.send(f"touch down {x1} {y1}")
        steps = 5
        for i in range(1, steps + 1):
            # (부가설명 : 선형 보간 — 시작점과 끝점 사이를 i/steps 비율만큼 이동한 좌표)
            xi = round(x1 + (x2 - x1) * i / steps)
            yi = round(y1 + (y2 - y1) * i / steps)
            self.send(f"touch move {xi} {yi}")
            time.sleep(0.015)
        time.sleep(max(0.0, seconds - steps * 0.015))
        self.send(f"touch up {x2} {y2}")

    def press(self, code: str) -> None:
        self.send(f"press {code}")

    def key_down(self, code: str) -> None:
        self.send(f"key down {code}")

    def key_up(self, code: str) -> None:
        self.send(f"key up {code}")

    def _close_socket(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None

    def close(self) -> None:
        if self._sock is not None:
            try:
                self._sock.sendall(b"quit\n")
            except OSError:
                pass
        self._close_socket()
        if self._proc is not None:
            self._proc.terminate()
            self._proc = None


class AdbController(Controller):
    concurrent_move = False  # 터치 한 손가락이라 이동과 공격을 번갈아 합니다

    def __init__(self, backend_cfg):
        self.cfg = backend_cfg
        self.base = [backend_cfg.adb_path, "-s", backend_cfg.serial]
        self._size: tuple[int, int] | None = None
        self.driver: InputDriver | MonkeyDriver | None = None

    # ---- adb 실행 ----
    def _run(self, args: list[str], timeout: float = 15) -> bytes:
        try:
            res = subprocess.run(args, capture_output=True, timeout=timeout)
        except FileNotFoundError as exc:
            raise ControllerError(f"adb 를 찾을 수 없습니다: {self.cfg.adb_path}  "
                                  "(LD플레이어 설치 폴더의 adb.exe 경로를 적어주세요)") from exc
        except subprocess.TimeoutExpired as exc:
            raise ControllerError(f"adb 응답 없음: {' '.join(args[3:])}") from exc
        if res.returncode != 0:
            msg = res.stderr.decode("utf-8", "replace").strip()
            raise ControllerError(f"adb 오류: {msg or res.returncode}")
        return res.stdout

    def _adb(self, *args: str, timeout: float = 15) -> bytes:
        return self._run(self.base + list(args), timeout)

    def _shell(self, cmd: str) -> None:
        self._adb("shell", cmd)

    # ---- 연결 ----
    def connect(self) -> None:
        if ":" in self.cfg.serial:  # 127.0.0.1:5555 같은 네트워크 주소면 먼저 connect
            out = self._run([self.cfg.adb_path, "connect", self.cfg.serial]).decode("utf-8", "replace")
            if "connected" not in out:
                raise ControllerError(f"adb connect 실패: {out.strip()}")
        state = self._adb("get-state").decode().strip()
        if state != "device":
            raise ControllerError(f"기기 상태가 '{state}' 입니다 (LD플레이어 ADB 디버깅을 켜 주세요)")
        frame = self.screenshot()
        log.info("LD플레이어 연결됨: %s, 화면 %dx%d", self.cfg.serial, frame.shape[1], frame.shape[0])
        if self.driver is not None:
            self.driver.close()
        if self.cfg.input_driver == "monkey":
            self.driver = MonkeyDriver(self.base, self.cfg.monkey_port)
        else:
            self.driver = InputDriver(self._shell)
        self.driver.start()

    def close(self) -> None:
        if self.driver is not None:
            self.driver.close()
            self.driver = None

    # ---- 화면 ----
    def screenshot(self) -> np.ndarray:
        img = parse_raw_screencap(self._adb("exec-out", "screencap", timeout=10))
        self._size = (img.shape[1], img.shape[0])
        return img

    def _px(self, rx: float, ry: float) -> tuple[int, int]:
        if self._size is None:
            self.screenshot()
        w, h = self._size
        return int(rx * w), int(ry * h)

    def _driver(self):
        if self.driver is None:
            raise ControllerError("LD플레이어에 연결되지 않았습니다")
        return self.driver

    # ---- 입력 ----
    def click(self, rx: float, ry: float) -> None:
        x, y = self._px(rx, ry)
        self._driver().tap(x, y, self.cfg.tap_hold)

    def tap_key(self, key: str, hold: float | None = None) -> None:
        self._driver().press(android_keycode(key))

    def key_down(self, key: str) -> None:
        self._driver().key_down(android_keycode(key))

    def key_up(self, key: str) -> None:
        self._driver().key_up(android_keycode(key))

    def press_slot(self, slot: str) -> None:
        if self.cfg.hotbar_mode == "tap":
            rx, ry = self.cfg.hotbar_taps[str(slot)]
            self.click(rx, ry)
        else:
            self.tap_key(slot)

    def move(self, vec: Sequence[float], seconds: float) -> None:
        jx, jy = self._px(*self.cfg.joystick)
        radius = self.cfg.joystick_radius * self._size[1]
        tx, ty = int(jx + vec[0] * radius), int(jy + vec[1] * radius)
        self._driver().hold_drag(jx, jy, tx, ty, seconds)

    def release_direction(self) -> None:
        pass  # move() 가 끝날 때 손가락을 떼므로 따로 할 일 없음
