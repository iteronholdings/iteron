"""단축키(F8 시작/일시정지, F9 종료) 감지."""

from __future__ import annotations

from . import winapi


class Hotkeys:
    def __init__(self, toggle: str = "F8", stop: str = "F9"):
        self._keys = {"toggle": winapi.vk_code(toggle), "stop": winapi.vk_code(stop)}
        self._was_down = {name: False for name in self._keys}
        self.labels = {"toggle": toggle.upper(), "stop": stop.upper()}

    def poll(self) -> set[str]:
        """'방금 눌린' 단축키 이름들을 돌려줍니다.

        (부가설명 : 키를 꾹 누르고 있으면 매번 '눌림'으로 잡혀서 켜졌다 꺼졌다 반복하게 돼요.
         그래서 '이전엔 안 눌렸는데 지금 눌림' 인 순간(상승 에지)만 이벤트로 셉니다.)
        """
        events: set[str] = set()
        for name, vk in self._keys.items():
            down = winapi.is_key_down(vk)
            if down and not self._was_down[name]:
                events.add(name)
            self._was_down[name] = down
        return events
