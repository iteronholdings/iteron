"""컨트롤러(입력/화면 담당)의 공통 틀.

(부가설명 : '추상 클래스(ABC)' 는 "이런 기능들이 꼭 있어야 한다"는 설계도입니다.
 PC 창 방식(WindowController)과 LD플레이어 방식(AdbController)은 내부 동작이 완전히 다르지만,
 둘 다 이 틀을 따르기 때문에 사냥 로직(bot.py)은 어느 쪽인지 몰라도 똑같이 쓸 수 있어요.
 이걸 '다형성(polymorphism)' 이라고 합니다.)
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from typing import Sequence

import numpy as np


class ControllerError(RuntimeError):
    """창을 못 찾음, ADB 연결 끊김 등 입력/화면 장치 문제."""


class Controller(ABC):
    # True 면 "이동 키를 누른 채로 공격" 가능(PC). False 면 이동 → 공격을 번갈아 함(ADB 터치).
    concurrent_move: bool = False

    def connect(self) -> None:
        """게임 창/에뮬레이터에 연결."""

    def close(self) -> None:
        """정리(연결 끊기 등)."""

    def focus(self) -> None:
        """게임 창을 앞으로 (필요한 경우만)."""

    # (부가설명 : @abstractmethod 가 붙은 함수는 자식 클래스가 '반드시' 직접 만들어야 합니다.
    #  안 만들면 객체를 생성할 때 바로 오류가 나서 빠뜨린 걸 알 수 있어요.)
    @abstractmethod
    def screenshot(self) -> np.ndarray:
        """게임 화면을 BGR 이미지(높이×너비×3)로."""

    @abstractmethod
    def click(self, rx: float, ry: float) -> None:
        """화면 비율 좌표(0~1) 를 클릭/터치."""

    @abstractmethod
    def tap_key(self, key: str, hold: float | None = None) -> None:
        """키를 한 번 눌렀다 뗌."""

    @abstractmethod
    def key_down(self, key: str) -> None: ...

    @abstractmethod
    def key_up(self, key: str) -> None: ...

    def press_slot(self, slot: str) -> None:
        """무기 슬롯 선택. 기본은 숫자키, LD플레이어는 핫바 터치로 바꿔 씁니다(오버라이드)."""
        self.tap_key(slot)

    def hold_direction(self, vec: Sequence[float]) -> None:
        """그 방향으로 계속 이동(키를 누른 채 유지). concurrent_move 인 컨트롤러만 지원."""
        raise NotImplementedError

    def release_direction(self) -> None:
        """이동 멈춤."""

    def move(self, vec: Sequence[float], seconds: float) -> None:
        """seconds 동안 vec 방향으로 이동하고 멈춤."""
        self.hold_direction(vec)
        try:
            time.sleep(seconds)
        finally:
            self.release_direction()

    def release_all(self) -> None:
        """눌려 있는 모든 입력을 뗌(일시정지/종료할 때 키가 눌린 채 남지 않게)."""
        self.release_direction()
