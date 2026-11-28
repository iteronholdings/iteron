"""테스트 공용 도구 — 가짜 시계/컨트롤러/인식기.

(부가설명 : 진짜 게임 없이 로직만 검사하려고 '가짜 객체(mock/fake)'를 만듭니다.
 bot.py 는 컨트롤러가 진짜인지 가짜인지 모르기 때문에(다형성) 그대로 테스트할 수 있어요.)
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from macro.controllers.base import Controller  # noqa: E402


class FakeClock:
    def __init__(self, start: float = 1_000_000.0):
        self.now = start

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


class FakeController(Controller):
    def __init__(self, clock: FakeClock, concurrent: bool = True, size=(800, 600)):
        self.clock = clock
        self.concurrent_move = concurrent
        self.size = size
        self.actions: list[tuple] = []
        self.direction = None

    def screenshot(self):
        w, h = self.size
        return np.zeros((h, w, 3), dtype=np.uint8)

    def click(self, rx, ry):
        self.actions.append(("click", round(rx, 3), round(ry, 3)))

    def tap_key(self, key, hold=None):
        self.actions.append(("key", key))

    def key_down(self, key):
        self.actions.append(("down", key))

    def key_up(self, key):
        self.actions.append(("up", key))

    def press_slot(self, slot):
        self.actions.append(("slot", slot))

    def hold_direction(self, vec):
        self.direction = (round(vec[0], 3), round(vec[1], 3))
        self.actions.append(("hold", self.direction))

    def release_direction(self):
        if self.direction is not None:
            self.actions.append(("release",))
        self.direction = None

    def move(self, vec, seconds):
        self.actions.append(("move", (round(vec[0], 3), round(vec[1], 3)), seconds))
        self.clock.sleep(seconds)

    def of(self, kind):
        return [a for a in self.actions if a[0] == kind]


@dataclass
class FakeSpec:
    name: str
    threshold: float = 0.8
    usable: bool = True
    variants: list = field(default_factory=list)


class FakeDetector:
    """script[이름] = 매번 돌려줄 결과 목록, 또는 호출할 때마다 하나씩 꺼낼 리스트의 리스트(queue)."""

    def __init__(self):
        self.script: dict[str, object] = {}
        self.queues: dict[str, list] = {}

    def load_target(self, name, templates=(), threshold=0.8, hsv_lower=None, hsv_upper=None,
                    min_area=30.0, full_frame=False):
        return FakeSpec(name, threshold, usable=bool(templates) or hsv_lower is not None)

    def prepare(self, frame):
        return frame

    def find(self, view, spec, max_results=5):
        if spec.name in self.queues and self.queues[spec.name]:
            return list(self.queues[spec.name].pop(0))[:max_results]
        return list(self.script.get(spec.name, []))[:max_results]

    def find_many(self, view, specs, max_results=5):
        out = []
        for s in specs:
            out += self.find(view, s, max_results)
        return out


class FakeHotkeys:
    labels = {"toggle": "F8", "stop": "F9"}

    def __init__(self):
        self.pending: list[set[str]] = []

    def poll(self):
        return self.pending.pop(0) if self.pending else set()


@pytest.fixture
def clock():
    return FakeClock()
