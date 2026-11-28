"""이동 관련 계산 — 방향 벡터, 순찰 경로, 타겟 고르기.

화면 좌표 기준: x 는 오른쪽이 +, y 는 아래쪽이 + 입니다(이미지 좌표계).
로블록스 기본 카메라(캐릭터 뒤 위쪽)에서는 화면 위쪽 = 캐릭터 앞쪽(W) 입니다.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Iterable, Sequence

if TYPE_CHECKING:
    from .vision import Detection

Vector = tuple[float, float]  # (부가설명 : '타입 별칭'. 긴 타입 이름에 짧은 별명을 붙여서 읽기 쉽게)

DIRECTION_KEYS: dict[str, Vector] = {"w": (0.0, -1.0), "s": (0.0, 1.0), "a": (-1.0, 0.0), "d": (1.0, 0.0)}
# 대각선 판정 기준: sin(22.5°) ≈ 0.38 → 8방향(상하좌우+대각선)으로 나눕니다.
DIAGONAL = 0.38


def keys_to_vector(keys: str) -> Vector:
    """'wd' → (0.707, -0.707) 처럼 키 조합을 길이 1짜리 방향 벡터로."""
    x = y = 0.0
    for ch in keys.lower():
        if ch not in DIRECTION_KEYS:
            raise ValueError(f"이동 키는 w/a/s/d 만 쓸 수 있습니다: {keys!r}")
        dx, dy = DIRECTION_KEYS[ch]  # (부가설명 : 튜플 '언패킹' — (a, b) 를 두 변수에 한 번에 나눠 담기)
        x += dx
        y += dy
    length = math.hypot(x, y)  # (부가설명 : hypot = √(x²+y²), 벡터의 길이)
    if length == 0:
        raise ValueError(f"방향이 서로 상쇄돼서 움직일 수 없습니다: {keys!r}")
    return (x / length, y / length)


def vector_to_keys(vec: Sequence[float]) -> list[str]:
    """방향 벡터 → 눌러야 할 w/a/s/d 키 목록 (PC 용)."""
    x, y = vec
    keys: list[str] = []
    if y <= -DIAGONAL:
        keys.append("w")
    elif y >= DIAGONAL:
        keys.append("s")
    if x <= -DIAGONAL:
        keys.append("a")
    elif x >= DIAGONAL:
        keys.append("d")
    return keys


class Steering:
    """타겟(몬스터) 위치를 보고 어느 방향으로 갈지 정합니다."""

    def __init__(self, character_pos: Sequence[float], near_distance: float):
        self.cx, self.cy = float(character_pos[0]), float(character_pos[1])
        self.near = near_distance

    def plan(self, target: "Detection") -> tuple[Vector | None, float]:
        """(가야 할 방향 또는 None(충분히 가까움), 거리) 를 돌려줍니다."""
        dx, dy = target.x - self.cx, target.y - self.cy
        dist = math.hypot(dx, dy)
        if dist <= self.near:
            return None, dist
        return (dx / dist, dy / dist), dist


class Patrol:
    """몬스터가 안 보일 때 정해진 경로를 반복해서 돌아다닙니다."""

    def __init__(self, steps: Iterable[dict]):
        self._steps: list[tuple[Vector, float]] = [
            (keys_to_vector(str(s["keys"])), float(s["seconds"])) for s in steps
        ]  # (부가설명 : '리스트 컴프리헨션' — for 문으로 리스트 만드는 걸 한 줄로)
        if not self._steps:
            raise ValueError("순찰 경로가 비어 있습니다")
        self._i = 0

    def next(self) -> tuple[Vector, float]:
        step = self._steps[self._i]
        self._i = (self._i + 1) % len(self._steps)  # (부가설명 : % 나머지 연산 → 끝까지 가면 0 으로 돌아감)
        return step


def pick_target(detections: Iterable["Detection"], priorities: dict[str, int],
                char_pos: Sequence[float], ignored: set[str] = frozenset()) -> "Detection | None":
    """우선순위가 가장 높은 것, 같으면 가장 가까운 것을 고릅니다."""
    candidates = [d for d in detections if d.name not in ignored]
    if not candidates:
        return None
    # (부가설명 : key 에 튜플을 주면 첫 값으로 비교하고, 같으면 두 번째 값으로 비교.
    #  -priority 로 음수를 붙인 이유: min() 은 작은 걸 고르는데 우리는 '큰' 우선순위를 원하니까)
    return min(candidates, key=lambda d: (-priorities.get(d.name, 0), d.distance_to(char_pos)))
