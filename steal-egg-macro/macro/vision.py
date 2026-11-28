"""화면 인식 — 템플릿 매칭(같은 그림 찾기)과 색상 찾기.

템플릿 매칭이란?
  작은 그림(템플릿, 예: 몬스터 이름표)을 큰 스크린샷 위에서 한 칸씩 밀어보며
  "얼마나 비슷한지" 점수(0~1)를 매기고, 점수가 threshold 이상인 곳을 찾는 방법입니다.
  3D 몬스터 몸통은 각도마다 모양이 달라서 잘 안 잡히고,
  머리 위 '이름표/체력바' 처럼 항상 같은 모양인 2D UI 를 자르는 게 훨씬 정확합니다.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Sequence

import cv2  # (부가설명 : OpenCV — 이미지 처리 라이브러리. pip install opencv-python)
import numpy as np  # (부가설명 : NumPy — 숫자 배열 계산 라이브러리. 이미지는 결국 숫자 배열(높이×너비×색))

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# 한글 경로 대응 이미지 읽기/쓰기
# (부가설명 : cv2.imread 는 윈도우에서 경로에 한글이 있으면 실패합니다(예: C:\Users\홍길동\...).
#  그래서 파일을 바이트로 읽은 뒤 imdecode 로 해석하는 우회 방법을 씁니다.)
# ---------------------------------------------------------------------------
def imread_unicode(path, flags: int = cv2.IMREAD_COLOR):
    path = Path(path)
    if not path.is_file():
        return None
    data = np.fromfile(str(path), dtype=np.uint8)
    if data.size == 0:
        return None
    return cv2.imdecode(data, flags)


def imwrite_unicode(path, image) -> bool:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ok, buf = cv2.imencode(path.suffix or ".png", image)
    if ok:
        buf.tofile(str(path))
    return bool(ok)


# ---------------------------------------------------------------------------
# 결과/설정 자료형
# ---------------------------------------------------------------------------
@dataclass(frozen=True)  # (부가설명 : frozen=True → 만든 뒤 값을 못 바꾸는 '불변' 객체. 실수 방지)
class Detection:
    """찾은 결과 하나. 좌표는 전부 화면 비율(0~1)이고 x, y 는 '중심점' 입니다."""
    name: str
    x: float
    y: float
    w: float
    h: float
    score: float

    def distance_to(self, pos: Sequence[float]) -> float:
        return math.hypot(self.x - pos[0], self.y - pos[1])


@dataclass
class TargetSpec:
    """무엇을 찾을지(템플릿 이미지들 또는 색 범위)."""
    name: str
    threshold: float
    variants: list[np.ndarray] = field(default_factory=list)  # 템플릿 × 크기별로 미리 줄여둔 흑백 이미지
    hsv_lower: np.ndarray | None = None
    hsv_upper: np.ndarray | None = None
    min_area: float = 30.0
    full_frame: bool = False  # True = 화면 전체에서 찾기, False = search_region 안에서만

    @property  # (부가설명 : @property → 함수인데 spec.usable 처럼 괄호 없이 값처럼 읽을 수 있음)
    def usable(self) -> bool:
        return bool(self.variants) or self.hsv_lower is not None


class PreparedView:
    """인식하기 좋게 가공한 화면(잘라내기 + 축소 + 흑백)."""

    def __init__(self, frame: np.ndarray, region: Sequence[float], scale: float):
        h, w = frame.shape[:2]  # (부가설명 : 이미지 배열 모양은 (높이, 너비, 색채널) 순서!)
        x1, y1 = int(round(region[0] * w)), int(round(region[1] * h))
        x2, y2 = max(x1 + 1, int(round(region[2] * w))), max(y1 + 1, int(round(region[3] * h)))
        crop = frame[y1:y2, x1:x2]  # (부가설명 : NumPy 슬라이싱 [세로범위, 가로범위] 로 이미지 자르기)
        if scale != 1.0:
            crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        self.bgr = crop
        self.gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        self._hsv: np.ndarray | None = None
        self.frame_w, self.frame_h = w, h
        self.ox, self.oy = x1, y1
        self.scale = scale

    @property
    def hsv(self) -> np.ndarray:
        # 색 찾기를 쓸 때만 변환(게으른 계산, lazy) → 안 쓰면 시간 낭비 없음
        if self._hsv is None:
            self._hsv = cv2.cvtColor(self.bgr, cv2.COLOR_BGR2HSV)
        return self._hsv

    def to_detection(self, name: str, x: float, y: float, bw: float, bh: float, score: float) -> Detection:
        """가공된 이미지의 픽셀 좌표 → 원본 화면 비율 좌표."""
        s = self.scale
        cx = (self.ox + (x + bw / 2) / s) / self.frame_w
        cy = (self.oy + (y + bh / 2) / s) / self.frame_h
        return Detection(name, cx, cy, bw / s / self.frame_w, bh / s / self.frame_h, score)


class FrameView:
    """스크린샷 한 장. 여러 몬스터를 찾을 때 가공 작업을 한 번만 하도록 결과를 캐시합니다."""

    def __init__(self, frame: np.ndarray, region: Sequence[float], scale: float):
        self.frame = frame
        self._region = tuple(region)
        self._scale = scale
        self._cache: dict[bool, PreparedView] = {}

    def get(self, full_frame: bool) -> PreparedView:
        if full_frame not in self._cache:
            region = (0.0, 0.0, 1.0, 1.0) if full_frame else self._region
            self._cache[full_frame] = PreparedView(self.frame, region, self._scale)
        return self._cache[full_frame]


Box = tuple[float, float, float, float, float]  # x, y, w, h, score


def _iou(a: Box, b: Box) -> float:
    """두 상자가 얼마나 겹치는지(0=안 겹침, 1=완전히 같음). Intersection over Union."""
    ax2, ay2, bx2, by2 = a[0] + a[2], a[1] + a[3], b[0] + b[2], b[1] + b[3]
    iw = max(0.0, min(ax2, bx2) - max(a[0], b[0]))
    ih = max(0.0, min(ay2, by2) - max(a[1], b[1]))
    inter = iw * ih
    union = a[2] * a[3] + b[2] * b[3] - inter
    return inter / union if union > 0 else 0.0


def nms(boxes: Iterable[Box], iou_threshold: float = 0.3) -> list[Box]:
    """Non-Maximum Suppression: 같은 물체에 상자가 여러 개 겹치면 점수가 제일 높은 것만 남김."""
    kept: list[Box] = []
    for box in sorted(boxes, key=lambda b: b[4], reverse=True):
        if all(_iou(box, k) < iou_threshold for k in kept):
            kept.append(box)
    return kept


class Detector:
    def __init__(self, vision_cfg):
        self.template_dir = Path(vision_cfg.template_dir)
        self.scale = float(vision_cfg.scale)
        self.match_scales = [float(s) for s in vision_cfg.match_scales]
        self.region = tuple(vision_cfg.search_region)

    # ---- 준비 ----
    def prepare(self, frame: np.ndarray) -> FrameView:
        return FrameView(frame, self.region, self.scale)

    def _view(self, view) -> FrameView:
        return self.prepare(view) if isinstance(view, np.ndarray) else view

    def load_target(self, name: str, templates: Iterable[str] = (), threshold: float = 0.8,
                    hsv_lower=None, hsv_upper=None, min_area: float = 30.0,
                    full_frame: bool = False) -> TargetSpec:
        """템플릿 파일들을 읽고, 여러 크기로 미리 줄여둡니다(멀리/가까이 있을 때 크기가 달라서)."""
        spec = TargetSpec(name=name, threshold=threshold, min_area=min_area, full_frame=full_frame)
        for fname in templates:
            path = self.template_dir / fname
            img = imread_unicode(path, cv2.IMREAD_GRAYSCALE)
            if img is None:
                log.warning("템플릿 이미지가 없습니다: %s  → calibrate 도구로 만들어 주세요", path)
                continue
            for s in self.match_scales:
                f = self.scale * s
                tw, th = round(img.shape[1] * f), round(img.shape[0] * f)
                if tw < 4 or th < 4:
                    continue  # 너무 작으면 아무 데나 다 맞아버려서 제외
                interp = cv2.INTER_AREA if f < 1 else cv2.INTER_LINEAR
                spec.variants.append(cv2.resize(img, (tw, th), interpolation=interp))
        if hsv_lower is not None and hsv_upper is not None:
            spec.hsv_lower = np.array(hsv_lower, dtype=np.uint8)
            spec.hsv_upper = np.array(hsv_upper, dtype=np.uint8)
        return spec

    # ---- 찾기 ----
    def _template_boxes(self, pv: PreparedView, spec: TargetSpec, max_results: int,
                        threshold: float) -> list[Box]:
        boxes: list[Box] = []
        img = pv.gray
        for tpl in spec.variants:
            th, tw = tpl.shape
            if th > img.shape[0] or tw > img.shape[1]:
                continue
            res = cv2.matchTemplate(img, tpl, cv2.TM_CCOEFF_NORMED)
            # 단색 템플릿이면 0으로 나누기가 생겨 nan/inf 가 나올 수 있어서 정리
            res = np.nan_to_num(res, nan=-1.0, posinf=-1.0, neginf=-1.0)
            for _ in range(max_results):
                _, max_val, _, (x, y) = cv2.minMaxLoc(res)  # 가장 점수 높은 위치
                if max_val < threshold:
                    break
                boxes.append((float(x), float(y), float(tw), float(th), float(max_val)))
                # 방금 찾은 곳 주변을 지워서 다음 반복에서 '다른' 위치를 찾게 함
                res[max(0, y - th // 2): y + th // 2 + 1, max(0, x - tw // 2): x + tw // 2 + 1] = -1.0
        return boxes

    def _color_boxes(self, pv: PreparedView, spec: TargetSpec) -> list[Box]:
        # (부가설명 : HSV = 색상(H)·채도(S)·밝기(V). RGB 보다 "파란색 범위" 같은 조건을 걸기 쉬움.
        #  OpenCV 에서 H 는 0~179, S·V 는 0~255 범위입니다.)
        mask = cv2.inRange(pv.hsv, spec.hsv_lower, spec.hsv_upper)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        min_area = spec.min_area * pv.scale * pv.scale  # 축소한 만큼 면적 기준도 줄임
        boxes: list[Box] = []
        for c in contours:
            x, y, w, h = cv2.boundingRect(c)
            if w * h >= min_area:
                boxes.append((float(x), float(y), float(w), float(h), 1.0))
        return boxes

    def find(self, view, spec: TargetSpec, max_results: int = 5) -> list[Detection]:
        if not spec.usable:
            return []
        pv = self._view(view).get(spec.full_frame)
        boxes = self._template_boxes(pv, spec, max_results, spec.threshold)
        if spec.hsv_lower is not None:
            boxes += self._color_boxes(pv, spec)
        return [pv.to_detection(spec.name, *b) for b in nms(boxes)[:max_results]]

    def find_many(self, view, specs: Iterable[TargetSpec], max_results: int = 5) -> list[Detection]:
        fv = self._view(view)
        found: list[Detection] = []
        for spec in specs:
            found += self.find(fv, spec, max_results)
        return found

    def best_score(self, view, spec: TargetSpec) -> float:
        """threshold 와 상관없이 가장 높은 점수 (threshold 조정할 때 참고용)."""
        pv = self._view(view).get(spec.full_frame)
        boxes = self._template_boxes(pv, spec, 1, threshold=-1.0)
        return max((b[4] for b in boxes), default=0.0)


def draw_detections(frame: np.ndarray, detections: Iterable[Detection]) -> np.ndarray:
    """찾은 위치에 상자를 그린 이미지(확인용)."""
    out = frame.copy()
    h, w = out.shape[:2]
    for d in detections:
        x1, y1 = int((d.x - d.w / 2) * w), int((d.y - d.h / 2) * h)
        x2, y2 = int((d.x + d.w / 2) * w), int((d.y + d.h / 2) * h)
        cv2.rectangle(out, (x1, y1), (x2, y2), (0, 255, 0), 2)
        cv2.putText(out, f"{d.name} {d.score:.2f}", (x1, max(12, y1 - 4)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1, cv2.LINE_AA)
    return out
