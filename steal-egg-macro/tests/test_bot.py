from __future__ import annotations

import pytest

from macro.bot import Bot, StopMacro
from macro.config import load_profile
from macro.vision import Detection

from conftest import FakeController, FakeDetector, FakeHotkeys


def make_bot(clock, *, concurrent=True, profile=None, detector=None, hotkeys=None):
    profile = profile or load_profile("chrome")
    ctrl = FakeController(clock, concurrent=concurrent)
    detector = detector or FakeDetector()
    bot = Bot(profile, ctrl, detector, hotkeys or FakeHotkeys(), autostart=True,
              clock=clock, sleep=clock.sleep, wall_clock=clock, use_state_file=False)
    return bot, ctrl, detector


def det(name, x, y, score=0.9):
    return Detection(name, x, y, 0.05, 0.03, score)


def test_weapon_cycle_skips_slot_2_and_rotates(clock):
    bot, ctrl, _ = make_bot(clock)
    bot.combat.attack_for(2.0, (0.5, 0.5))
    slots = [a[1] for a in ctrl.of("slot")]
    assert "2" not in slots
    assert slots[:10] == ["1", "3", "4", "5", "6", "7", "8", "9", "0", "1"]
    # 같은 번호가 연속으로 눌리면 무기가 해제되므로 절대 연속되면 안 됨
    assert all(a != b for a, b in zip(slots, slots[1:]))
    assert len(ctrl.of("click")) == len(slots)


def test_hunt_moves_toward_monster_while_attacking(clock):
    bot, ctrl, detector = make_bot(clock)
    detector.script["monster1"] = [det("monster1", 0.2, 0.2)]  # 왼쪽 위 = 앞쪽 왼편
    bot.tick()
    holds = ctrl.of("hold")
    assert holds, "몬스터 쪽으로 이동 키를 눌러야 함"
    vx, vy = holds[0][1]
    assert vx < 0 and vy < 0
    assert ("click", 0.2, 0.2) in ctrl.actions  # 몬스터 위치를 조준해서 클릭
    assert bot.engagement.name == "monster1"


def test_close_monster_attacks_in_place(clock):
    bot, ctrl, detector = make_bot(clock)
    cx, cy = bot.p.movement.character_pos
    detector.script["monster2"] = [det("monster2", cx + 0.02, cy - 0.02)]
    bot.tick()
    assert not ctrl.of("hold")
    assert ctrl.of("slot")


def test_priority_prefers_golem_over_closer_monster(clock):
    bot, ctrl, detector = make_bot(clock)
    detector.script["monster1"] = [det("monster1", 0.5, 0.55)]
    detector.script["golem"] = [det("golem", 0.9, 0.2)]
    bot.tick()
    assert bot.engagement.name == "golem"


def test_no_monster_patrols(clock):
    bot, ctrl, _ = make_bot(clock)
    bot.tick()
    assert ctrl.of("hold")[0][1] == (0.0, -1.0)  # 순찰 첫 단계 = w
    bot.tick()
    assert ctrl.of("hold")[-1][1] == (1.0, 0.0)  # 두 번째 = d


def test_lost_target_counts_kill_after_misses(clock):
    bot, ctrl, detector = make_bot(clock)
    detector.queues["monster1"] = [[det("monster1", 0.3, 0.3)]]
    bot.tick()
    for _ in range(bot.p.vision.lost_after):
        bot.tick()
        assert bot.engagement is not None  # 잠깐 안 보이는 동안은 계속 그 자리를 때림
    bot.tick()
    assert bot.engagement is None
    assert bot.stats.kills["monster1"] == 1


def test_golem_gets_longer_fight_then_ignored(clock):
    bot, ctrl, detector = make_bot(clock)
    detector.script["golem"] = [det("golem", 0.5, 0.5)]
    golem = bot.monster_cfg["golem"]
    start = clock.now
    for _ in range(10_000):  # 안전장치: 무한 반복 방지
        bot.tick()
        if "golem" in bot.ignore_until:
            break
    # 일반 몬스터(15초)보다 훨씬 오래(90초) 때린 뒤에야 포기
    assert clock.now - start > golem.max_fight_seconds > bot.monster_cfg["monster1"].max_fight_seconds
    assert bot.stats.gave_up["golem"] == 1
    assert bot.ignore_until["golem"] > clock.now


def test_dragon_fight_until_gone(clock):
    bot, ctrl, detector = make_bot(clock)
    profile = bot.p
    # 3번 보이고 그 뒤 사라짐
    detector.queues["dragon"] = [[det("dragon", 0.5, 0.3)]] * 4
    bot.tick()
    assert bot.stats.dragons_killed == 1
    assert bot.dragon_cooldown_until > clock.now
    # 쿨다운 동안은 드래곤 확인을 안 함
    detector.script["dragon"] = [det("dragon", 0.5, 0.3)]
    bot.tick()
    assert bot.stats.dragons_killed == 1
    assert profile.dragon.cooldown_after_kill > 0


def test_dragon_gives_up_on_death(clock):
    profile = load_profile("chrome")
    profile.dragon.death_templates = ["dead.png"]
    bot, ctrl, detector = make_bot(clock, profile=profile)
    detector.queues["dragon"] = [[det("dragon", 0.5, 0.3)]] * 3
    detector.queues["death"] = [[], [det("death", 0.5, 0.5)]]
    bot.tick()
    assert bot.stats.dragon_failed == 1
    assert bot.dragon_cooldown_until >= clock.now + profile.dragon.cooldown_after_death - 60


def test_exchange_runs_every_interval(clock):
    profile = load_profile("chrome")
    profile.exchange.steps = [{"action": "click", "pos": [0.1, 0.2]}, {"action": "wait", "seconds": 1}]
    bot, ctrl, _ = make_bot(clock, profile=profile)
    bot.tick()
    assert bot.stats.exchanges == 0
    clock.sleep(120 * 60)  # 2시간 뒤
    bot.tick()
    assert bot.stats.exchanges == 1
    assert ("click", 0.1, 0.2) in ctrl.actions
    assert bot.exchange_timer.remaining() == pytest.approx(120 * 60, abs=60)


def test_exchange_failure_retries_later(clock):
    profile = load_profile("chrome")  # 기본 예시는 템플릿 이미지가 아직 없음 → 실패해야 함
    profile.exchange.run_on_start = True
    bot, ctrl, _ = make_bot(clock, profile=profile)
    bot.tick()
    assert bot.stats.exchanges == 0
    assert bot.exchange_timer.remaining() == pytest.approx(profile.exchange.retry_minutes * 60, abs=30)


def test_adb_style_controller_moves_then_attacks(clock):
    bot, ctrl, detector = make_bot(clock, concurrent=False)
    detector.script["monster3"] = [det("monster3", 0.9, 0.5)]
    bot.tick()
    kinds = [a[0] for a in ctrl.actions]
    assert kinds.index("move") < kinds.index("slot")
    assert ctrl.of("move")[0][1][0] > 0  # 오른쪽으로


def test_stop_hotkey_raises_and_run_releases(clock):
    hotkeys = FakeHotkeys()
    bot, ctrl, detector = make_bot(clock, hotkeys=hotkeys)
    detector.script["monster1"] = [det("monster1", 0.2, 0.2)]
    hotkeys.pending = [set(), set(), set(), {"stop"}]
    bot.run()  # StopMacro 를 내부에서 처리하고 정상 종료해야 함
    assert ctrl.direction is None  # 이동 키가 눌린 채로 남지 않음
    hotkeys.pending = [{"stop"}]
    with pytest.raises(StopMacro):
        bot.checkpoint()


def test_real_detector_end_to_end(clock, tmp_path):
    """진짜 인식기(Detector)로: 가짜 게임 화면에 몬스터 그림 → 찾아서 → 그 위치를 클릭."""
    import numpy as np

    from macro.calibrate import Calibrator
    from macro.vision import Detector, imwrite_unicode
    from test_vision import make_pattern

    profile = load_profile("chrome")
    profile.vision.template_dir = tmp_path
    imwrite_unicode(tmp_path / "monster1.png", make_pattern())
    scene = np.random.default_rng(7).integers(0, 120, (600, 800, 3), dtype=np.uint8)
    scene[200:248, 136:184] = make_pattern()  # 중심 (160, 224) → 비율 (0.2, 0.373)

    detector = Detector(profile.vision)
    ctrl = FakeController(clock)
    ctrl.screenshot = lambda: scene
    bot = Bot(profile, ctrl, detector, FakeHotkeys(), autostart=True,
              clock=clock, sleep=clock.sleep, wall_clock=clock, use_state_file=False)
    bot.tick()
    assert bot.engagement is not None and bot.engagement.name == "monster1"
    clicks = ctrl.of("click")
    assert clicks and abs(clicks[0][1] - 0.2) < 0.02 and abs(clicks[0][2] - 0.373) < 0.02

    # calibrate 도구의 인식 테스트(d 키)도 같은 화면에서 동작해야 함
    tool = Calibrator(profile, detector, frame=scene)
    tool.detect()
    assert any(d.name == "monster1" for d in tool.detections)
