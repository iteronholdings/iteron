"""'N분마다 한 번' 타이머 — 재화 교환용. 마지막 실행 시각을 파일에 저장해서
매크로를 껐다 켜도 2시간 주기가 이어집니다."""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Callable

log = logging.getLogger(__name__)


class IntervalTimer:
    def __init__(self, interval_seconds: float, state_file: Path | None = None, key: str = "last_run",
                 run_on_start: bool = False, clock: Callable[[], float] = time.time):
        self.interval = float(interval_seconds)
        self.state_file = state_file
        self.key = key
        self._clock = clock  # time.time = '실제 시각'(초). 파일에 저장해도 의미가 유지됨
        now = clock()
        last = self._load()
        if run_on_start:
            self.next_at = now
        elif last is not None:
            self.next_at = last + self.interval  # 이미 지났으면 바로 실행됨
        else:
            self.next_at = now + self.interval

    # (부가설명 : 이름 앞 _ 는 "클래스 안에서만 쓰는 함수"라는 파이썬 관례. 강제는 아니지만 약속이에요.)
    def _load(self) -> float | None:
        if self.state_file is None or not self.state_file.is_file():
            return None
        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
            return float(data[self.key])
        except (ValueError, KeyError, TypeError, OSError):
            return None

    def _save(self, last: float) -> None:
        if self.state_file is None:
            return
        try:
            data = {}
            if self.state_file.is_file():
                data = json.loads(self.state_file.read_text(encoding="utf-8"))
            data[self.key] = last
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.state_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.state_file)  # 임시파일에 쓰고 바꿔치기 → 쓰다가 꺼져도 파일이 안 깨짐
        except (OSError, ValueError) as exc:
            log.warning("상태 파일 저장 실패: %s", exc)

    def due(self) -> bool:
        return self._clock() >= self.next_at

    def remaining(self) -> float:
        return max(0.0, self.next_at - self._clock())

    def mark_done(self) -> None:
        now = self._clock()
        self.next_at = now + self.interval
        self._save(now)

    def postpone(self, seconds: float) -> None:
        self.next_at = self._clock() + seconds

    def next_time_text(self) -> str:
        return time.strftime("%H:%M", time.localtime(self.next_at))
