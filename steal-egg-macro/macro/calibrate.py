"""설정 도우미 — 좌표 따기 / 템플릿(그림) 자르기 / 인식 테스트.

실행:
  python -m macro.calibrate --profile chrome
  python -m macro.calibrate --profile ldplayer
  python -m macro.calibrate --profile chrome --image screenshots/예전캡처.png   (저장된 사진으로)

창에서 쓰는 키:
  마우스 왼쪽 클릭 : 그 위치의 비율 좌표 + 색(HSV) 출력 → 설정 파일에 복사
  t : 템플릿 자르기 (드래그로 영역 선택 → Enter → 콘솔에 파일 이름 입력)
  d : 지금 화면에서 몬스터/드래곤/버튼 인식 테스트 (점수 출력)
  r : 게임 화면 다시 캡처
  s : 지금 화면을 screenshots 폴더에 저장
  q 또는 ESC : 종료
"""

from __future__ import annotations

import argparse
import sys
import time

import cv2
import numpy as np

from . import winapi
from .bot import load_specs
from .config import PROJECT_ROOT, ConfigError, load_profile
from .controllers import ControllerError, make_controller
from .steps import compile_steps
from .vision import Detector, draw_detections, imread_unicode, imwrite_unicode

WINDOW = "calibrate"  # OpenCV 창 제목은 한글이 깨져서 영어로
MAX_W, MAX_H = 1280, 760


class Calibrator:
    def __init__(self, profile, detector: Detector, ctrl=None, frame: np.ndarray | None = None):
        self.p = profile
        self.detector = detector
        self.ctrl = ctrl
        self.frame = frame
        self.points: list[tuple[float, float]] = []
        self.detections = []
        self.hover: tuple[int, int] | None = None

    # ---- 화면 ----
    def capture(self) -> None:
        if self.ctrl is None:
            print("사진 모드라 다시 캡처할 수 없습니다.")
            return
        self.ctrl.focus()
        time.sleep(0.4)
        self.frame = self.ctrl.screenshot()
        self.detections = []
        print(f"캡처 완료 ({self.frame.shape[1]}x{self.frame.shape[0]})")

    def _scale(self) -> float:
        h, w = self.frame.shape[:2]
        return min(MAX_W / w, MAX_H / h, 1.0)  # 화면보다 크면 줄여서 보여줌

    def render(self) -> np.ndarray:
        img = draw_detections(self.frame, self.detections) if self.detections else self.frame.copy()
        h, w = img.shape[:2]
        for rx, ry in self.points[-10:]:
            cv2.drawMarker(img, (int(rx * w), int(ry * h)), (0, 0, 255), cv2.MARKER_CROSS, 18, 2)
        s = self._scale()
        disp = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else img
        if self.hover:
            hx, hy = self.hover
            text = f"({hx / disp.shape[1]:.3f}, {hy / disp.shape[0]:.3f})"
            cv2.putText(disp, text, (hx + 12, hy - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 1, cv2.LINE_AA)
        cv2.putText(disp, "click=pos  t=template  d=detect  r=recapture  s=save  q=quit",
                    (8, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
        return disp

    def on_mouse(self, event, x, y, _flags, _param) -> None:
        if event == cv2.EVENT_MOUSEMOVE:
            self.hover = (x, y)
        elif event == cv2.EVENT_LBUTTONDOWN:
            s = self._scale()
            fx, fy = min(int(x / s), self.frame.shape[1] - 1), min(int(y / s), self.frame.shape[0] - 1)
            rx, ry = fx / self.frame.shape[1], fy / self.frame.shape[0]
            self.points.append((rx, ry))
            b, g, r = (int(v) for v in self.frame[fy, fx])
            h, sat, val = (int(v) for v in cv2.cvtColor(np.uint8([[[b, g, r]]]), cv2.COLOR_BGR2HSV)[0, 0])
            print(f"pos = [{rx:.3f}, {ry:.3f}]    색 HSV = [{h}, {sat}, {val}]  (RGB {r},{g},{b})")

    # ---- 템플릿 ----
    def crop_template(self) -> None:
        s = self._scale()
        disp = cv2.resize(self.frame, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else self.frame
        print("마우스로 드래그해서 영역을 고르고 Enter(또는 Space). 취소는 c")
        x, y, w, h = cv2.selectROI("crop", disp, showCrosshair=True, fromCenter=False)
        cv2.destroyWindow("crop")
        if w == 0 or h == 0:
            print("취소했습니다.")
            return
        # 보여준 크기 → 원본 크기로 되돌려서 자르기 (템플릿은 원본 해상도로 저장해야 함)
        fx, fy, fw, fh = int(x / s), int(y / s), int(w / s), int(h / s)
        crop = self.frame[fy:fy + fh, fx:fx + fw]
        name = input("저장할 파일 이름 (예: golem, dragon, exchange_button): ").strip()
        if not name:
            print("이름이 없어서 저장하지 않았습니다.")
            return
        if not name.lower().endswith(".png"):
            name += ".png"
        path = self.p.vision.template_dir / name
        if imwrite_unicode(path, crop):
            print(f"저장됨 → {path}  ({fw}x{fh})")
            print(f'  프로필에 templates = ["{name}"] 처럼 적어주세요.')
        else:
            print("저장 실패")

    # ---- 인식 테스트 ----
    def detect(self) -> None:
        # 템플릿을 방금 새로 만들었을 수 있으니 매번 다시 읽음
        specs = load_specs(self.p, self.detector)
        targets = list(specs.monsters)
        targets += [x for x in (specs.dragon, specs.death) if x is not None]
        for step in compile_steps(self.p.exchange.steps + self.p.dragon.on_detect, self.detector):
            if step.spec is not None and step.spec.usable:
                targets.append(step.spec)
        if not targets:
            print("인식할 템플릿이 하나도 없습니다. 먼저 t 로 템플릿을 만들어 주세요.")
            return
        view = self.detector.prepare(self.frame)
        self.detections = []
        print("---- 인식 결과 ----")
        for spec in targets:
            found = self.detector.find(view, spec)
            best = self.detector.best_score(view, spec) if spec.variants else 0.0
            mark = "O" if found else "X"
            print(f"[{mark}] {spec.name:<20} 찾음 {len(found)}개 | 최고점수 {best:.3f} (기준 {spec.threshold})")
            self.detections += found
        print("팁: 찾아야 하는데 X 면 threshold 를 최고점수보다 조금 낮게, 엉뚱한 곳이 잡히면 높게.")

    def save_screenshot(self) -> None:
        path = PROJECT_ROOT / "screenshots" / f"{self.p.name}_{time.strftime('%Y%m%d_%H%M%S')}.png"
        imwrite_unicode(path, self.frame)
        print(f"저장됨 → {path}")

    def loop(self) -> None:
        cv2.namedWindow(WINDOW)
        cv2.setMouseCallback(WINDOW, self.on_mouse)
        while True:
            cv2.imshow(WINDOW, self.render())
            key = cv2.waitKey(30) & 0xFF
            if key in (ord("q"), 27) or cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                break
            if key == ord("t"):
                self.crop_template()
            elif key == ord("d"):
                self.detect()
            elif key == ord("r"):
                self.capture()
            elif key == ord("s"):
                self.save_screenshot()
        cv2.destroyAllWindows()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m macro.calibrate", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--profile", default="chrome")
    parser.add_argument("--image", help="게임 대신 이 사진 파일로 작업")
    args = parser.parse_args(argv)

    winapi.set_dpi_aware()
    try:
        profile = load_profile(args.profile)
    except ConfigError as exc:
        print(f"[설정 오류] {exc}")
        return 2
    detector = Detector(profile.vision)

    ctrl = None
    if args.image:
        frame = imread_unicode(args.image)
        if frame is None:
            print(f"사진을 열 수 없습니다: {args.image}")
            return 1
    else:
        ctrl = make_controller(profile)
        try:
            ctrl.connect()
        except ControllerError as exc:
            print(f"연결 실패: {exc}")
            return 1
        frame = None

    tool = Calibrator(profile, detector, ctrl, frame)
    try:
        if frame is None:
            tool.capture()
        print(__doc__)
        tool.loop()
    finally:
        if ctrl is not None:
            ctrl.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
