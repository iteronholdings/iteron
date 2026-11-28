"""사냥 매크로의 '두뇌' — 무엇을 할지 정하는 상태 머신.

매 틱(tick)마다 순서대로:
  1) 재화 교환 시간이 됐으면 → 교환
  2) (몇 초마다) 드래곤이 보이면 → 드래곤 전투 모드
  3) 몬스터를 찾아서 → 우선순위 높은/가까운 몬스터로 다가가며 무기 스왑 공격
     몬스터가 안 보이면 → 순찰 경로를 돌면서 공격(주변에 있을 수 있으니)

(부가설명 : '상태 머신'이란 지금 상태(사냥/드래곤/교환)에 따라 할 행동이 정해지고,
 조건(드래곤 발견, 2시간 경과 등)이 맞으면 다른 상태로 넘어가는 구조입니다. 게임 AI 에서 아주 흔해요.)
"""

from __future__ import annotations

import logging
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Callable

from .combat import Combat
from .controllers.base import Controller, ControllerError
from .navigation import Patrol, Steering, pick_target
from .scheduler import IntervalTimer
from .steps import compile_steps, run_steps

log = logging.getLogger("macro")


class StopMacro(Exception):
    """종료 단축키가 눌렸을 때 모든 루프를 빠져나오기 위한 신호."""


@dataclass
class Engagement:
    """지금 싸우고 있는 몬스터 정보."""
    name: str
    started: float
    last: object  # Detection
    misses: int = 0

    def same_target(self, det, tolerance: float = 0.25) -> bool:
        return det.name == self.name and det.distance_to((self.last.x, self.last.y)) <= tolerance


@dataclass
class Stats:
    started: float
    kills: Counter = field(default_factory=Counter)  # (부가설명 : Counter = 개수 세기 전용 딕셔너리)
    gave_up: Counter = field(default_factory=Counter)
    dragons_killed: int = 0
    dragon_failed: int = 0
    exchanges: int = 0

    def summary(self, now: float) -> str:
        minutes = int((now - self.started) // 60)
        kills = ", ".join(f"{k} {v}" for k, v in sorted(self.kills.items())) or "없음"
        return (f"[통계] {minutes}분 경과 | 처치(추정): {kills} | 드래곤 처치 {self.dragons_killed}"
                f"/실패 {self.dragon_failed} | 교환 {self.exchanges}회")


@dataclass
class Specs:
    monsters: list
    dragon: object | None
    death: object | None


def load_specs(profile, detector) -> Specs:
    """프로필에 적힌 템플릿 이미지들을 읽어서 '찾을 대상' 목록을 만듭니다."""
    monsters = []
    for m in profile.monsters:
        spec = detector.load_target(m.name, m.templates, m.threshold, m.hsv_lower, m.hsv_upper, m.min_area)
        if spec.usable:
            monsters.append(spec)
        else:
            log.warning("몬스터 '%s' 는 템플릿/색 설정이 없어 인식하지 않습니다", m.name)
    d = profile.dragon
    dragon = death = None
    if d.enabled:
        dragon = detector.load_target("dragon", d.templates, d.threshold, full_frame=True)
        if not dragon.usable:
            log.warning("드래곤 템플릿이 없어서 드래곤 감지는 꺼집니다")
            dragon = None
        if d.death_templates:
            death = detector.load_target("death", d.death_templates, d.death_threshold, full_frame=True)
            death = death if death.usable else None
    return Specs(monsters, dragon, death)


class Bot:
    def __init__(self, profile, ctrl: Controller, detector, hotkeys, *, autostart: bool = False,
                 clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
                 wall_clock: Callable[[], float] = time.time, use_state_file: bool = True):
        # (부가설명 : 매개변수 목록의 * 뒤에 있는 것들은 반드시 autostart=True 처럼 '이름을 붙여서' 넘겨야 함)
        self.p = profile
        self.ctrl = ctrl
        self.detector = detector
        self.hotkeys = hotkeys
        self.autostart = autostart
        self._clock = clock
        self._sleep = sleep

        self.specs = load_specs(profile, detector)
        self.monster_cfg = {m.name: m for m in profile.monsters}
        self.priorities = {m.name: m.priority for m in profile.monsters}
        self.combat = Combat(ctrl, profile.combat, checkpoint=self.checkpoint, clock=clock, sleep=sleep)
        self.steering = Steering(profile.movement.character_pos, profile.movement.near_distance)
        self.patrol = Patrol(profile.movement.patrol)

        ex = profile.exchange
        self.exchange_timer: IntervalTimer | None = None
        self.exchange_steps = []
        if ex.enabled:
            self.exchange_timer = IntervalTimer(
                ex.interval_minutes * 60, profile.state_file if use_state_file else None,
                key="exchange_last", run_on_start=ex.run_on_start, clock=wall_clock)
            self.exchange_steps = compile_steps(ex.steps, detector)
            if not self.exchange_steps:
                log.warning("교환이 켜져 있지만 exchange.steps 가 비어 있습니다")
        self.dragon_steps = compile_steps(profile.dragon.on_detect, detector)

        self.engagement: Engagement | None = None
        self.ignore_until: dict[str, float] = {}
        now = clock()
        self.next_dragon_check = now
        self.dragon_cooldown_until = 0.0
        self.next_status = now + profile.status_every
        self.stats = Stats(started=now)

    # ------------------------------------------------------------------
    # 공용 도구
    # ------------------------------------------------------------------
    def checkpoint(self) -> None:
        """단축키 확인: 종료면 StopMacro, 일시정지면 다시 누를 때까지 대기."""
        events = self.hotkeys.poll()
        if "stop" in events:
            raise StopMacro
        if "toggle" in events:
            self.ctrl.release_all()
            log.info("일시정지 (%s 를 누르면 재개)", self.hotkeys.labels["toggle"])
            self._wait_for_toggle()
            log.info("재개")
            self.ctrl.focus()

    def _wait_for_toggle(self) -> None:
        while True:
            events = self.hotkeys.poll()
            if "stop" in events:
                raise StopMacro
            if "toggle" in events:
                return
            time.sleep(0.05)  # 대기 중엔 진짜 시간으로 쉼

    def wait(self, seconds: float) -> None:
        """기다리는 중에도 단축키에 반응하는 sleep."""
        end = self._clock() + seconds
        while True:
            self.checkpoint()
            left = end - self._clock()
            if left <= 0:
                return
            self._sleep(min(0.05, left))

    def advance(self, vec, seconds: float, target=None) -> None:
        """vec 방향으로 움직이면서(또는 제자리에서) 공격. vec 가 None 이면 제자리."""
        aim = self.combat.aim_point(target)
        if vec is None:
            self.ctrl.release_direction()
            self.combat.attack_for(seconds, aim)
        elif self.ctrl.concurrent_move:
            self.ctrl.hold_direction(vec)  # PC: 이동 키를 누른 '채로'
            self.combat.attack_for(seconds, aim)  # 무기 스왑 공격
        else:
            self.ctrl.move(vec, seconds)  # LD플레이어: 먼저 이동하고
            self.combat.attack_for(self.p.movement.attack_seconds_after_move, aim)  # 그 다음 공격

    # ------------------------------------------------------------------
    # 메인 루프
    # ------------------------------------------------------------------
    def run(self) -> None:
        keys = self.hotkeys.labels
        log.info("준비 완료. [%s] 시작/일시정지, [%s] 종료", keys["toggle"], keys["stop"])
        if self.exchange_timer:
            log.info("다음 재화 교환: %s", self.exchange_timer.next_time_text())
        failures = 0
        try:
            if not self.autostart:
                log.info("%s 를 누르면 시작합니다...", keys["toggle"])
                self._wait_for_toggle()
            self.ctrl.focus()
            log.info("매크로 시작!")
            while True:
                self.checkpoint()
                try:
                    self.tick()
                    failures = 0
                except ControllerError as exc:
                    failures += 1
                    log.error("입력/화면 오류: %s (%d/5)", exc, failures)
                    self._safe_release()
                    if failures >= 5:
                        log.error("계속 실패해서 매크로를 멈춥니다.")
                        break
                    self.wait(5)
                    try:
                        self.ctrl.connect()
                    except ControllerError as exc2:
                        log.error("재연결 실패: %s", exc2)
        except (StopMacro, KeyboardInterrupt):
            log.info("종료 요청을 받았습니다.")
        finally:
            self._safe_release()
            log.info(self.stats.summary(self._clock()))

    def _safe_release(self) -> None:
        try:
            self.ctrl.release_all()
        except Exception:  # 종료 중 정리 단계라 어떤 오류든 무시
            pass

    def tick(self) -> None:
        now = self._clock()
        if now >= self.next_status:
            self.next_status = now + self.p.status_every
            log.info(self.stats.summary(now))

        if self.exchange_timer is not None and self.exchange_timer.due():
            self.do_exchange()

        view = self.detector.prepare(self.ctrl.screenshot())

        if self.specs.dragon is not None and now >= self.next_dragon_check and now >= self.dragon_cooldown_until:
            self.next_dragon_check = now + self.p.dragon.check_every
            found = self.detector.find(view, self.specs.dragon, max_results=1)
            if found:
                self.boss_fight(found[0])
                return

        detections = self.detector.find_many(view, self.specs.monsters)
        self.hunt_step(detections)

    # ------------------------------------------------------------------
    # 사냥
    # ------------------------------------------------------------------
    def _end_engagement(self) -> None:
        if self.engagement is not None:
            self.stats.kills[self.engagement.name] += 1
            log.info("%s 처치(추정)", self.engagement.name)
        self.engagement = None

    def hunt_step(self, detections) -> None:
        now = self._clock()
        mv = self.p.movement
        ignored = {name for name, until in self.ignore_until.items() if until > now}
        target = pick_target(detections, self.priorities, mv.character_pos, ignored)
        eng = self.engagement

        if target is None:
            # 잠깐 안 보이는 것(이펙트에 가림 등)일 수 있으니 몇 번은 마지막 위치를 계속 때림
            if eng is not None and eng.misses < self.p.vision.lost_after:
                eng.misses += 1
                self.advance(None, mv.step_seconds, eng.last)
                return
            self._end_engagement()
            vec, seconds = self.patrol.next()
            self.advance(vec, seconds, None)
            return

        if eng is None or not eng.same_target(target):
            if eng is not None:
                self._end_engagement()
            self.engagement = eng = Engagement(target.name, now, target)
            log.debug("타겟: %s (%.2f, %.2f) 점수 %.2f", target.name, target.x, target.y, target.score)
        else:
            eng.last = target
            eng.misses = 0

        cfg = self.monster_cfg.get(target.name)
        if cfg is not None and now - eng.started > cfg.max_fight_seconds:
            log.info("%s 를 %d초 넘게 못 잡아서 %d초 동안 무시합니다",
                     target.name, cfg.max_fight_seconds, cfg.ignore_seconds)
            self.stats.gave_up[target.name] += 1
            self.ignore_until[target.name] = now + cfg.ignore_seconds
            self.engagement = None
            vec, seconds = self.patrol.next()
            self.advance(vec, seconds, None)
            return

        vec, _dist = self.steering.plan(target)
        self.advance(vec, mv.step_seconds, target)

    # ------------------------------------------------------------------
    # 드래곤
    # ------------------------------------------------------------------
    def boss_fight(self, first) -> None:
        d = self.p.dragon
        log.info("[드래곤] 발견! 전투 시작 (최대 %d초)", d.max_fight_seconds)
        self.ctrl.release_direction()
        self.engagement = None
        if self.dragon_steps:
            run_steps(self.dragon_steps, self.ctrl, self.detector, self.wait, self._clock)

        start = last_dodge = self._clock()
        last = first
        misses = 0
        dodge_dir = 1.0
        while self._clock() - start < d.max_fight_seconds:
            self.checkpoint()
            view = self.detector.prepare(self.ctrl.screenshot())
            if self.specs.death is not None and self.detector.find(view, self.specs.death, max_results=1):
                log.warning("[드래곤] 캐릭터 사망 감지 → 드래곤 포기 (%d초 동안 재도전 안 함)",
                            d.cooldown_after_death)
                self._finish_boss(killed=False, cooldown=d.cooldown_after_death)
                return
            found = self.detector.find(view, self.specs.dragon, max_results=3)
            if found:
                misses = 0
                last = max(found, key=lambda det: det.score)
            else:
                misses += 1
                if misses >= d.lost_after:
                    log.info("[드래곤] 더 이상 보이지 않음 → 처치(추정)")
                    self._finish_boss(killed=True, cooldown=d.cooldown_after_kill)
                    return
            now = self._clock()
            if d.dodge_every > 0 and now - last_dodge >= d.dodge_every:
                # 좌우로 번갈아 피하면서 공격 (패턴 공격을 조금이라도 덜 맞게)
                last_dodge = now
                dodge_dir = -dodge_dir
                self.advance((dodge_dir, 0.0), d.dodge_seconds, last)
                continue
            vec, _ = self.steering.plan(last)
            self.advance(vec, self.p.movement.step_seconds, last)
        log.warning("[드래곤] %d초 안에 못 잡아서 포기합니다", d.max_fight_seconds)
        self._finish_boss(killed=False, cooldown=d.cooldown_after_death)

    def _finish_boss(self, killed: bool, cooldown: float) -> None:
        self.ctrl.release_direction()
        if killed:
            self.stats.dragons_killed += 1
        else:
            self.stats.dragon_failed += 1
        self.dragon_cooldown_until = self._clock() + cooldown

    # ------------------------------------------------------------------
    # 재화 교환
    # ------------------------------------------------------------------
    def do_exchange(self) -> None:
        log.info("[교환] 재화 교환을 시작합니다")
        self.ctrl.release_all()
        self.engagement = None
        ok = run_steps(self.exchange_steps, self.ctrl, self.detector, self.wait, self._clock)
        if ok:
            self.exchange_timer.mark_done()
            self.stats.exchanges += 1
            log.info("[교환] 완료. 다음 교환: %s", self.exchange_timer.next_time_text())
        else:
            retry = self.p.exchange.retry_minutes
            self.exchange_timer.postpone(retry * 60)
            log.warning("[교환] 실패 → %d분 뒤 다시 시도합니다", retry)
