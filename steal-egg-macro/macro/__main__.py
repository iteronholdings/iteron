"""매크로 실행 진입점.

사용법:
  python -m macro --profile chrome      ← 크롬/PC 로블록스
  python -m macro --profile ldplayer    ← LD플레이어

(부가설명 : 'python -m 폴더이름' 으로 실행하면 그 폴더(패키지)의 __main__.py 가 실행됩니다.)
"""

from __future__ import annotations

import argparse
import logging
import sys

from . import winapi
from .bot import Bot
from .config import PROJECT_ROOT, ConfigError, load_profile
from .controllers import ControllerError, make_controller
from .hotkeys import Hotkeys
from .vision import Detector


def setup_console() -> None:
    # 콘솔이 표현 못 하는 글자가 있어도 프로그램이 죽지 않도록
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")


def setup_logging(profile_name: str, verbose: bool = False) -> None:
    logs = PROJECT_ROOT / "logs"
    logs.mkdir(exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(message)s", "%H:%M:%S")
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
    # (부가설명 : 핸들러 = 로그를 '어디로' 보낼지. 화면(콘솔)과 파일 두 군데로 동시에 남깁니다)
    for handler in (logging.StreamHandler(sys.stdout),
                    logging.FileHandler(logs / f"{profile_name}.log", encoding="utf-8")):
        handler.setFormatter(fmt)
        root.addHandler(handler)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m macro", description="로블록스 '계란을 훔치다' 사냥 매크로")
    parser.add_argument("--profile", default="chrome", help="profiles 폴더의 프로필 이름 또는 .toml 경로")
    parser.add_argument("--autostart", action="store_true", help="단축키를 기다리지 않고 바로 시작")
    parser.add_argument("--verbose", action="store_true", help="자세한 로그(타겟 좌표 등) 출력")
    args = parser.parse_args(argv)

    setup_console()
    winapi.set_dpi_aware()
    try:
        profile = load_profile(args.profile)
    except ConfigError as exc:
        print(f"[설정 오류] {exc}")
        return 2
    setup_logging(profile.name, args.verbose)
    log = logging.getLogger("macro")

    ctrl = make_controller(profile)
    try:
        ctrl.connect()
    except ControllerError as exc:
        log.error("연결 실패: %s", exc)
        return 1

    try:
        # 윈도우가 아니면 단축키를 감지할 수 없어서 바로 시작 (Ctrl+C 로 종료)
        autostart = args.autostart or not winapi.IS_WINDOWS
        bot = Bot(profile, ctrl, Detector(profile.vision),
                  Hotkeys(profile.hotkeys.toggle, profile.hotkeys.stop), autostart=autostart)
        bot.run()
    finally:
        ctrl.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
