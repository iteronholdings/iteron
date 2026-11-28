"""PC 창 방식 — 로블록스 PC 플레이어 / 크롬 바로가기 창 / (키매핑을 쓰는) LD플레이어 창.

키보드·마우스 입력을 윈도우 SendInput 으로 보내고, 화면은 mss 로 캡처합니다.
주의: 로블록스는 '맨 앞에 있는 창'에만 입력이 들어가서, 이 방식은 게임 창이 앞에 있어야 합니다.
"""

from __future__ import annotations

import time
from typing import Sequence

import numpy as np

from .. import winapi
from ..navigation import vector_to_keys
from .base import Controller, ControllerError


class WindowController(Controller):
    concurrent_move = True

    def __init__(self, backend_cfg):
        self.cfg = backend_cfg
        self.hwnd: int | None = None
        self._sct = None
        self._held_dir: set[str] = set()  # 지금 누르고 있는 이동 키들
        self._held_keys: set[str] = set()  # 스텝 등에서 누르고 있는 그 밖의 키들

    def connect(self) -> None:
        if not winapi.IS_WINDOWS:
            raise ControllerError("window 방식은 윈도우에서만 동작합니다.")
        self.hwnd = winapi.find_window(self.cfg.window_title, self.cfg.window_class)
        if not self.hwnd:
            raise ControllerError(
                f"제목에 '{self.cfg.window_title}' 가 들어간 창을 못 찾았습니다. 게임을 먼저 켜 주세요.")
        if self._sct is None:
            import mss  # (부가설명 : 필요할 때만 import → 리눅스 테스트 환경에서도 이 파일을 읽을 수 있음)
            self._sct = mss.mss()

    def _rect(self) -> tuple[int, int, int, int]:
        if not winapi.is_window(self.hwnd):
            raise ControllerError("게임 창이 닫혔습니다.")
        left, top, w, h = winapi.client_rect(self.hwnd)
        if w <= 0 or h <= 0:
            raise ControllerError("게임 창이 최소화돼 있습니다.")
        return left, top, w, h

    def focus(self) -> None:
        if self.hwnd:
            winapi.focus_window(self.hwnd)

    def screenshot(self) -> np.ndarray:
        left, top, w, h = self._rect()
        shot = self._sct.grab({"left": left, "top": top, "width": w, "height": h})
        # mss 는 BGRA(4채널)로 주므로 앞의 3채널(BGR)만 씁니다.
        return np.ascontiguousarray(np.asarray(shot)[:, :, :3])

    def click(self, rx: float, ry: float) -> None:
        left, top, w, h = self._rect()
        winapi.click_at(left + rx * w, top + ry * h)

    def tap_key(self, key: str, hold: float | None = None) -> None:
        winapi.key_down(key)
        time.sleep(self.cfg.key_hold if hold is None else hold)
        winapi.key_up(key)

    def key_down(self, key: str) -> None:
        winapi.key_down(key)
        self._held_keys.add(key)

    def key_up(self, key: str) -> None:
        winapi.key_up(key)
        self._held_keys.discard(key)

    def hold_direction(self, vec: Sequence[float]) -> None:
        want = set(vector_to_keys(vec))
        # (부가설명 : 집합 빼기(-) 로 '이제 필요 없는 키'와 '새로 눌러야 할 키'만 골라서 처리)
        for k in self._held_dir - want:
            winapi.key_up(k)
        for k in want - self._held_dir:
            winapi.key_down(k)
        self._held_dir = want

    def release_direction(self) -> None:
        for k in self._held_dir:
            winapi.key_up(k)
        self._held_dir = set()

    def release_all(self) -> None:
        self.release_direction()
        for k in list(self._held_keys):
            self.key_up(k)
