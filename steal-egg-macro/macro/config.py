"""프로필(TOML 설정 파일)을 읽어서 파이썬 객체로 바꾸고, 잘못 적은 곳이 있으면 알려주는 모듈."""

from __future__ import annotations

import tomllib  # (부가설명 : 파이썬 3.11 부터 들어있는 TOML 읽기 라이브러리. 따로 설치할 필요 없음)
from dataclasses import dataclass, field, fields
from pathlib import Path

from .keys import SCANCODES, android_keycode, normalize_key
from .steps import validate_steps

# (부가설명 : __file__ = 지금 이 파이썬 파일의 경로. .parent 를 두 번 → macro 폴더의 상위 = 프로젝트 폴더)
PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROFILES_DIR = PROJECT_ROOT / "profiles"


class ConfigError(Exception):
    """설정 파일이 잘못됐을 때 내는 오류."""


# ---------------------------------------------------------------------------
# (부가설명 : @dataclass 를 붙이면 __init__ 같은 귀찮은 코드를 파이썬이 자동으로 만들어 줍니다.
#  "이름: 타입 = 기본값" 만 적으면 설정값을 담는 상자(클래스)가 완성돼요.
#  리스트처럼 '바뀔 수 있는' 기본값은 field(default_factory=...) 로 적어야 객체끼리 공유되지 않습니다.)
# ---------------------------------------------------------------------------
@dataclass
class BackendConfig:
    type: str = "window"                 # "window"(PC 창 입력) 또는 "adb"(LD플레이어)
    # --- window 방식 ---
    window_title: str = "Roblox"
    window_class: str = ""
    key_hold: float = 0.015
    # --- adb 방식 ---
    adb_path: str = "adb"
    serial: str = "emulator-5554"
    input_driver: str = "monkey"         # "monkey"(빠름) 또는 "input"(느리지만 단순)
    monkey_port: int = 1080
    hotbar_mode: str = "tap"             # "tap"(핫바 좌표 터치) 또는 "key"(숫자키 이벤트)
    hotbar_taps: dict[str, list[float]] = field(default_factory=dict)
    joystick: list[float] = field(default_factory=lambda: [0.15, 0.75])
    joystick_radius: float = 0.10
    tap_hold: float = 0.03


@dataclass
class HotkeyConfig:
    toggle: str = "F8"
    stop: str = "F9"


@dataclass
class CombatConfig:
    slots: list[str] = field(default_factory=lambda: ["1", "3", "4", "5", "6", "7", "8", "9", "0"])
    switch_delay: float = 0.04
    click_delay: float = 0.03
    click_after_switch: bool = True
    attack_point: list[float] = field(default_factory=lambda: [0.5, 0.45])
    aim_at_target: bool = True


@dataclass
class MovementConfig:
    character_pos: list[float] = field(default_factory=lambda: [0.5, 0.58])
    near_distance: float = 0.10
    step_seconds: float = 0.4
    attack_seconds_after_move: float = 0.6
    patrol: list[dict] = field(default_factory=lambda: [
        {"keys": "w", "seconds": 1.5}, {"keys": "d", "seconds": 0.8},
        {"keys": "s", "seconds": 1.5}, {"keys": "a", "seconds": 0.8},
    ])


@dataclass
class VisionConfig:
    template_dir: Path | str = "templates"
    scale: float = 0.5
    match_scales: list[float] = field(default_factory=lambda: [0.85, 1.0, 1.15])
    search_region: list[float] = field(default_factory=lambda: [0.0, 0.08, 1.0, 0.85])
    lost_after: int = 3


@dataclass
class MonsterConfig:
    name: str
    templates: list[str] = field(default_factory=list)
    threshold: float = 0.78
    hsv_lower: list[int] | None = None
    hsv_upper: list[int] | None = None
    min_area: float = 30.0
    priority: int = 1
    max_fight_seconds: float = 20.0
    ignore_seconds: float = 15.0
    enabled: bool = True


@dataclass
class DragonConfig:
    enabled: bool = False
    templates: list[str] = field(default_factory=list)
    threshold: float = 0.75
    check_every: float = 3.0
    max_fight_seconds: float = 300.0
    lost_after: int = 8
    dodge_every: float = 4.0
    dodge_seconds: float = 0.5
    death_templates: list[str] = field(default_factory=list)
    death_threshold: float = 0.8
    cooldown_after_death: float = 120.0
    cooldown_after_kill: float = 30.0
    on_detect: list[dict] = field(default_factory=list)


@dataclass
class ExchangeConfig:
    enabled: bool = False
    interval_minutes: float = 120.0
    run_on_start: bool = False
    retry_minutes: float = 5.0
    steps: list[dict] = field(default_factory=list)


@dataclass
class Profile:
    name: str
    path: Path
    backend: BackendConfig
    hotkeys: HotkeyConfig
    combat: CombatConfig
    movement: MovementConfig
    vision: VisionConfig
    monsters: list[MonsterConfig]
    dragon: DragonConfig
    exchange: ExchangeConfig
    status_every: float = 60.0

    @property
    def state_file(self) -> Path:
        return PROJECT_ROOT / "state" / f"{self.name}.json"


# ---------------------------------------------------------------------------
# 읽기
# ---------------------------------------------------------------------------
def _build(cls, data, section: str):
    """dict → dataclass. 모르는 설정 이름이 있으면 오타일 확률이 높으니 바로 알려줍니다."""
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ConfigError(f"[{section}] 는 표(섹션) 형식이어야 합니다.")
    known = {f.name for f in fields(cls)}
    unknown = sorted(set(data) - known)
    if unknown:
        raise ConfigError(f"[{section}] 에 알 수 없는 설정 이름이 있습니다: {', '.join(unknown)} (오타 확인)")
    try:
        return cls(**data)  # (부가설명 : **dict 는 딕셔너리를 '이름=값' 인자들로 펼쳐서 넘기는 문법)
    except TypeError as exc:
        raise ConfigError(f"[{section}] 설정 오류: {exc}") from exc


def resolve_profile_path(name_or_path: str) -> Path:
    """'chrome' 처럼 이름만 주면 profiles/chrome.toml 을 찾아줍니다."""
    p = Path(name_or_path)
    if p.suffix.lower() == ".toml":
        return p if p.is_absolute() else (Path.cwd() / p)
    return PROFILES_DIR / f"{name_or_path}.toml"


def load_profile(name_or_path: str) -> Profile:
    path = resolve_profile_path(name_or_path)
    if not path.is_file():
        raise ConfigError(f"프로필 파일이 없습니다: {path}")
    try:
        # (부가설명 : with 문 = 파일을 열고, 블록이 끝나면 자동으로 닫아줌. "rb" = 바이너리 읽기 모드)
        with path.open("rb") as f:
            raw = tomllib.load(f)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path.name} 문법 오류: {exc}") from exc
    return parse_profile(raw, path)


def parse_profile(raw: dict, path: Path) -> Profile:
    allowed_top = {"name", "status_every", "backend", "hotkeys", "combat", "movement",
                   "vision", "monsters", "dragon", "exchange"}
    unknown = sorted(set(raw) - allowed_top)
    if unknown:
        raise ConfigError(f"알 수 없는 섹션/설정: {', '.join(unknown)}")

    vision = _build(VisionConfig, raw.get("vision"), "vision")
    vision.template_dir = _resolve_dir(vision.template_dir)

    monsters_raw = raw.get("monsters", [])
    if not isinstance(monsters_raw, list):
        raise ConfigError("monsters 는 [[monsters]] 블록 여러 개로 적어주세요.")
    monsters = [_build(MonsterConfig, m, f"monsters #{i + 1}") for i, m in enumerate(monsters_raw)]

    profile = Profile(
        name=str(raw.get("name", path.stem)),
        path=path,
        backend=_build(BackendConfig, raw.get("backend"), "backend"),
        hotkeys=_build(HotkeyConfig, raw.get("hotkeys"), "hotkeys"),
        combat=_build(CombatConfig, raw.get("combat"), "combat"),
        movement=_build(MovementConfig, raw.get("movement"), "movement"),
        vision=vision,
        monsters=[m for m in monsters if m.enabled],
        dragon=_build(DragonConfig, raw.get("dragon"), "dragon"),
        exchange=_build(ExchangeConfig, raw.get("exchange"), "exchange"),
        status_every=float(raw.get("status_every", 60.0)),
    )
    _validate(profile)
    return profile


def _resolve_dir(value) -> Path:
    p = Path(value)
    return p if p.is_absolute() else PROJECT_ROOT / p


# ---------------------------------------------------------------------------
# 검사
# ---------------------------------------------------------------------------
def _check_pos(pos, where: str, errors: list[str]) -> None:
    ok = (isinstance(pos, (list, tuple)) and len(pos) == 2
          and all(isinstance(v, (int, float)) and 0.0 <= v <= 1.0 for v in pos))
    if not ok:
        errors.append(f"{where}: 좌표는 [x, y] 이고 0~1 사이 비율이어야 합니다 (지금: {pos!r})")


def _key_checker(profile: Profile):
    """백엔드에 따라 '보낼 수 있는 키'인지 검사하는 함수를 돌려줍니다."""
    if profile.backend.type == "window":
        return lambda k: normalize_key(k) in SCANCODES

    def _android_ok(k: str) -> bool:
        try:
            android_keycode(k)
            return True
        except KeyError:
            return False
    return _android_ok


def _validate(p: Profile) -> None:
    errors: list[str] = []
    b = p.backend
    if b.type not in ("window", "adb"):
        errors.append(f"backend.type 은 'window' 또는 'adb' 여야 합니다 (지금: {b.type!r})")
    if b.input_driver not in ("monkey", "input"):
        errors.append("backend.input_driver 는 'monkey' 또는 'input' 이어야 합니다")
    if b.hotbar_mode not in ("tap", "key"):
        errors.append("backend.hotbar_mode 는 'tap' 또는 'key' 여야 합니다")
    _check_pos(b.joystick, "backend.joystick", errors)

    key_ok = _key_checker(p)
    c = p.combat
    if not c.slots:
        errors.append("combat.slots 가 비어 있습니다")
    for slot in c.slots:
        if b.type == "adb" and b.hotbar_mode == "tap":
            if str(slot) not in b.hotbar_taps:
                errors.append(f"backend.hotbar_taps 에 슬롯 \"{slot}\" 좌표가 없습니다")
            else:
                _check_pos(b.hotbar_taps[str(slot)], f"backend.hotbar_taps.{slot}", errors)
        elif not key_ok(slot):
            errors.append(f"combat.slots 의 {slot!r} 는 보낼 수 없는 키입니다")
    if c.switch_delay < 0 or c.click_delay < 0:
        errors.append("combat 의 delay 값은 0 이상이어야 합니다")
    _check_pos(c.attack_point, "combat.attack_point", errors)

    m = p.movement
    _check_pos(m.character_pos, "movement.character_pos", errors)
    if m.step_seconds <= 0:
        errors.append("movement.step_seconds 는 0 보다 커야 합니다")
    if not m.patrol:
        errors.append("movement.patrol 이 비어 있습니다")
    for i, step in enumerate(m.patrol, 1):
        if not isinstance(step, dict) or set(step) != {"keys", "seconds"}:
            errors.append(f"movement.patrol #{i}: {{ keys = \"w\", seconds = 1.0 }} 형식이어야 합니다")
            continue
        keys = str(step["keys"]).lower()
        if not keys or any(ch not in "wasd" for ch in keys):
            errors.append(f"movement.patrol #{i}: keys 는 w/a/s/d 조합이어야 합니다 (지금: {keys!r})")

    v = p.vision
    if not 0.1 <= v.scale <= 1.0:
        errors.append("vision.scale 은 0.1 ~ 1.0 사이여야 합니다")
    r = v.search_region
    if not (len(r) == 4 and 0 <= r[0] < r[2] <= 1 and 0 <= r[1] < r[3] <= 1):
        errors.append("vision.search_region 은 [x1, y1, x2, y2] (0~1, x1<x2, y1<y2) 이어야 합니다")

    names = [mon.name for mon in p.monsters]
    if len(names) != len(set(names)):
        errors.append("monsters 의 name 이 서로 겹칩니다")
    for mon in p.monsters:
        if (mon.hsv_lower is None) != (mon.hsv_upper is None):
            errors.append(f"monsters '{mon.name}': hsv_lower 와 hsv_upper 는 같이 적어야 합니다")
        if not 0 < mon.threshold <= 1:
            errors.append(f"monsters '{mon.name}': threshold 는 0~1 사이")

    errors += validate_steps(p.exchange.steps, "exchange.steps", key_ok)
    errors += validate_steps(p.dragon.on_detect, "dragon.on_detect", key_ok)

    if errors:
        raise ConfigError(f"{p.path.name} 설정에 문제가 있습니다:\n  - " + "\n  - ".join(errors))
