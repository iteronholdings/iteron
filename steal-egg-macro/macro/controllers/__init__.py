"""프로필 설정에 맞는 컨트롤러를 만들어 줍니다.

(부가설명 : 이렇게 '설정을 보고 알맞은 객체를 만들어 주는 함수'를 팩토리(factory) 함수라고 해요.)
"""

from __future__ import annotations

from .base import Controller, ControllerError


def make_controller(profile) -> Controller:
    if profile.backend.type == "adb":
        from .adb import AdbController
        return AdbController(profile.backend)
    from .window import WindowController
    return WindowController(profile.backend)


__all__ = ["Controller", "ControllerError", "make_controller"]
