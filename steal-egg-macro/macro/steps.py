"""'행동 순서(스텝)' 실행기 — 재화 교환, 드래곤 등장 시 행동 등을 설정 파일에 순서대로 적어두고 실행합니다.

게임 UI 를 코드에 박아두지 않고 설정 파일로 빼두면, 게임이 업데이트돼서 버튼 위치가 바뀌어도
코드를 고치지 않고 설정만 고치면 됩니다. (부가설명 : 이런 방식을 '데이터 주도(data-driven)' 설계라고 해요.)

지원하는 action:
  key          키 한 번 누르기           { action="key", key="e" }
  hold         키를 몇 초 누르고 있기     { action="hold", key="w", seconds=2 }
  click        좌표 클릭               { action="click", pos=[0.5, 0.6] }
  click_image  그림을 찾아서 클릭        { action="click_image", template="button.png", timeout=5 }
  wait_image   그림이 나올 때까지 대기    { action="wait_image", template="shop.png", timeout=10 }
  wait         그냥 기다리기            { action="wait", seconds=1 }
  move         w/a/s/d 방향으로 이동    { action="move", keys="wd", seconds=1.5 }
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable

from .navigation import keys_to_vector

if TYPE_CHECKING:  # (부가설명 : 타입 힌트용 import. 실제 실행 때는 건너뛰어서 '순환 import' 문제를 피합니다)
    from .controllers.base import Controller
    from .vision import Detector, TargetSpec

log = logging.getLogger(__name__)

# action 이름 → (꼭 있어야 하는 값, 있어도 되는 값)
_SCHEMA: dict[str, tuple[set[str], set[str]]] = {
    "key": ({"key"}, {"hold"}),
    "hold": ({"key", "seconds"}, set()),
    "click": ({"pos"}, set()),
    "click_image": ({"template"}, {"timeout", "threshold", "optional", "offset"}),
    "wait_image": ({"template"}, {"timeout", "threshold", "optional"}),
    "wait": ({"seconds"}, set()),
    "move": ({"keys", "seconds"}, set()),
}


def validate_steps(steps: Any, where: str, key_ok: Callable[[str], bool]) -> list[str]:
    """스텝 목록을 검사해서 문제점 문장 리스트를 돌려줍니다(문제 없으면 빈 리스트)."""
    if not isinstance(steps, list):
        return [f"{where}: [[...]] 블록 목록이어야 합니다"]
    errors: list[str] = []
    for i, step in enumerate(steps, 1):  # (부가설명 : enumerate(목록, 1) → 1번부터 번호를 같이 줌)
        tag = f"{where} #{i}"
        if not isinstance(step, dict) or "action" not in step:
            errors.append(f"{tag}: action 이 없습니다")
            continue
        action = step["action"]
        if action not in _SCHEMA:
            errors.append(f"{tag}: 모르는 action {action!r} (가능: {', '.join(_SCHEMA)})")
            continue
        need, allow = _SCHEMA[action]
        have = set(step) - {"action"}
        if need - have:
            errors.append(f"{tag} ({action}): {', '.join(sorted(need - have))} 값이 필요합니다")
        if have - need - allow:
            errors.append(f"{tag} ({action}): 모르는 값 {', '.join(sorted(have - need - allow))}")
        if "key" in step and not key_ok(str(step["key"])):
            errors.append(f"{tag}: 보낼 수 없는 키 {step['key']!r}")
        if "pos" in step:
            pos = step["pos"]
            if not (isinstance(pos, list) and len(pos) == 2
                    and all(isinstance(v, (int, float)) and 0 <= v <= 1 for v in pos)):
                errors.append(f"{tag}: pos 는 [x, y] (0~1 비율) 이어야 합니다")
        if action == "move":
            try:
                keys_to_vector(str(step.get("keys", "")))
            except ValueError as exc:
                errors.append(f"{tag}: {exc}")
    return errors


@dataclass
class Step:
    action: str
    data: dict
    spec: "TargetSpec | None" = None  # 그림 찾기용 템플릿(미리 읽어둠)

    def describe(self) -> str:
        detail = self.data.get("template") or self.data.get("key") or self.data.get("pos") or ""
        return f"{self.action} {detail}".strip()


def compile_steps(raw_steps: list[dict], detector: "Detector") -> list[Step]:
    """설정의 스텝들을 실행 준비 상태로 만듭니다(템플릿 이미지를 미리 읽어둠)."""
    compiled = []
    for raw in raw_steps:
        data = {k: v for k, v in raw.items() if k != "action"}
        spec = None
        if "template" in data:
            spec = detector.load_target(
                name=str(data["template"]),
                templates=[str(data["template"])],
                threshold=float(data.get("threshold", 0.8)),
                full_frame=True,  # 버튼/알림은 화면 어디든 있을 수 있으니 전체 화면에서 찾음
            )
        compiled.append(Step(raw["action"], data, spec))
    return compiled


def template_names(raw_steps: list[dict]) -> list[str]:
    return [str(s["template"]) for s in raw_steps if "template" in s]


def wait_for_image(step: Step, ctrl: "Controller", detector: "Detector",
                   wait: Callable[[float], None], clock: Callable[[], float] = time.monotonic):
    """그림이 화면에 나타날 때까지(최대 timeout 초) 찾아서 Detection 을 돌려줍니다. 못 찾으면 None."""
    if step.spec is None or not step.spec.usable:
        log.warning("템플릿 이미지가 없습니다: %s", step.data.get("template"))
        return None
    deadline = clock() + float(step.data.get("timeout", 5.0))
    while True:
        found = detector.find(ctrl.screenshot(), step.spec, max_results=1)
        if found:
            return found[0]
        if clock() >= deadline:
            return None
        wait(0.3)


def run_steps(steps: list[Step], ctrl: "Controller", detector: "Detector",
              wait: Callable[[float], None], clock: Callable[[], float] = time.monotonic) -> bool:
    """스텝을 순서대로 실행. 꼭 필요한 그림을 못 찾으면 False 를 돌려주고 멈춥니다."""
    for i, step in enumerate(steps, 1):
        d = step.data
        log.debug("스텝 %d: %s", i, step.describe())
        if step.action == "key":
            ctrl.tap_key(str(d["key"]), d.get("hold"))
        elif step.action == "hold":
            ctrl.key_down(str(d["key"]))
            try:  # (부가설명 : try/finally → 중간에 오류/중지가 나도 finally 는 꼭 실행 → 키가 눌린 채 남지 않음)
                wait(float(d["seconds"]))
            finally:
                ctrl.key_up(str(d["key"]))
        elif step.action == "click":
            ctrl.click(float(d["pos"][0]), float(d["pos"][1]))
        elif step.action == "wait":
            wait(float(d["seconds"]))
        elif step.action == "move":
            ctrl.move(keys_to_vector(str(d["keys"])), float(d["seconds"]))
        elif step.action in ("click_image", "wait_image"):
            det = wait_for_image(step, ctrl, detector, wait, clock)
            if det is None:
                if d.get("optional", False):
                    log.info("스텝 %d: '%s' 못 찾음 → 건너뜀(optional)", i, d["template"])
                    continue
                log.warning("스텝 %d: '%s' 를 찾지 못해서 중단합니다", i, d["template"])
                return False
            if step.action == "click_image":
                ox, oy = d.get("offset", [0.0, 0.0])
                ctrl.click(det.x + float(ox), det.y + float(oy))
    return True
