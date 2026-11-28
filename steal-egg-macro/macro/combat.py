"""무기 스왑 공격 — 1,3,4,5,6,7,8,9,0 을 번갈아 누르며 클릭해서 공격속도를 끌어올립니다.

원리: 무기마다 공격 쿨타임이 따로 돌기 때문에, 한 무기로 계속 때리는 것보다
'바꾸고 → 때리고 → 바꾸고 → 때리고' 를 반복하면 쿨타임을 기다리지 않고 계속 공격할 수 있습니다.
같은 번호를 두 번 연속 누르면 무기를 '해제'해 버리니까 항상 다음 번호로 넘어가게 했습니다.
"""

from __future__ import annotations

import time
from typing import Callable, Sequence


class Combat:
    def __init__(self, ctrl, cfg, checkpoint: Callable[[], None] | None = None,
                 clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep):
        self.ctrl = ctrl
        self.cfg = cfg
        self._checkpoint = checkpoint or (lambda: None)
        # (부가설명 : clock/sleep 을 '주입'받는 이유 → 테스트할 때 가짜 시계를 넣어서
        #  실제로 기다리지 않고도 "2시간 뒤" 같은 상황을 순식간에 시험할 수 있어요. 의존성 주입(DI))
        self._clock = clock
        self._sleep = sleep
        self._index = 0  # 다음에 누를 슬롯 위치 (호출 사이에도 이어짐)
        self.hits = 0

    def aim_point(self, target=None) -> tuple[float, float]:
        if target is not None and self.cfg.aim_at_target:
            return (target.x, target.y)
        return (float(self.cfg.attack_point[0]), float(self.cfg.attack_point[1]))

    def hit(self, aim: Sequence[float]) -> None:
        """다음 무기로 바꾸고 한 번 공격."""
        slot = self.cfg.slots[self._index]
        self._index = (self._index + 1) % len(self.cfg.slots)
        self.ctrl.press_slot(str(slot))
        if self.cfg.switch_delay > 0:
            self._sleep(self.cfg.switch_delay)
        if self.cfg.click_after_switch:
            self.ctrl.click(aim[0], aim[1])
        if self.cfg.click_delay > 0:
            self._sleep(self.cfg.click_delay)
        self.hits += 1

    def attack_for(self, seconds: float, aim: Sequence[float]) -> None:
        """seconds 동안 무기 스왑 공격을 반복(최소 1번)."""
        end = self._clock() + seconds
        while True:
            self.hit(aim)
            self._checkpoint()  # 일시정지/종료 단축키 확인
            if self._clock() >= end:
                break
