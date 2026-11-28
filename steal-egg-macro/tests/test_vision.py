from __future__ import annotations

from types import SimpleNamespace

import cv2
import numpy as np

from macro.vision import Detector, imread_unicode, imwrite_unicode, nms


def make_pattern(size=48) -> np.ndarray:
    """몬스터 이름표 대신 쓸, 특징이 뚜렷한 그림."""
    img = np.full((size, size, 3), 40, np.uint8)
    cv2.circle(img, (size // 3, size // 3), size // 5, (0, 200, 255), -1)
    cv2.rectangle(img, (size // 2, size // 2), (size - 6, size - 6), (255, 80, 0), -1)
    cv2.line(img, (0, size - 1), (size - 1, 0), (255, 255, 255), 2)
    return img


def make_scene(rng, h=480, w=640) -> np.ndarray:
    return rng.integers(0, 120, (h, w, 3), dtype=np.uint8)


def vision_cfg(tmp_path, **kw):
    cfg = dict(template_dir=tmp_path, scale=0.5, match_scales=[0.85, 1.0, 1.15],
               search_region=[0, 0, 1, 1], lost_after=3)
    cfg.update(kw)
    return SimpleNamespace(**cfg)


def test_template_found_at_right_place(tmp_path):
    rng = np.random.default_rng(1)
    pattern = make_pattern()
    imwrite_unicode(tmp_path / "mob.png", pattern)
    scene = make_scene(rng)
    scene[300:348, 100:148] = pattern
    d = Detector(vision_cfg(tmp_path))
    spec = d.load_target("mob", ["mob.png"], threshold=0.7)
    found = d.find(scene, spec)
    assert len(found) == 1
    assert abs(found[0].x - 124 / 640) < 0.02 and abs(found[0].y - 324 / 480) < 0.02
    assert found[0].score > 0.8


def test_template_found_when_bigger(tmp_path):
    rng = np.random.default_rng(2)
    pattern = make_pattern()
    imwrite_unicode(tmp_path / "mob.png", pattern)
    big = cv2.resize(pattern, None, fx=1.15, fy=1.15)
    scene = make_scene(rng)
    scene[50:50 + big.shape[0], 400:400 + big.shape[1]] = big
    d = Detector(vision_cfg(tmp_path))
    found = d.find(scene, d.load_target("mob", ["mob.png"], threshold=0.7))
    assert found and abs(found[0].x - (400 + big.shape[1] / 2) / 640) < 0.02


def test_two_monsters_and_nothing_false(tmp_path):
    rng = np.random.default_rng(3)
    pattern = make_pattern()
    imwrite_unicode(tmp_path / "mob.png", pattern)
    scene = make_scene(rng)
    scene[40:88, 40:88] = pattern
    scene[380:428, 520:568] = pattern
    d = Detector(vision_cfg(tmp_path))
    spec = d.load_target("mob", ["mob.png"], threshold=0.7)
    assert len(d.find(scene, spec)) == 2
    assert d.find(make_scene(rng), spec) == []


def test_search_region_excludes_ui(tmp_path):
    rng = np.random.default_rng(4)
    pattern = make_pattern()
    imwrite_unicode(tmp_path / "mob.png", pattern)
    scene = make_scene(rng)
    scene[5:53, 300:348] = pattern  # 화면 맨 위(UI 영역)
    d = Detector(vision_cfg(tmp_path, search_region=[0, 0.15, 1, 1]))
    assert d.find(scene, d.load_target("mob", ["mob.png"], 0.7)) == []
    assert d.find(scene, d.load_target("mob", ["mob.png"], 0.7, full_frame=True))


def test_color_detection(tmp_path):
    scene = np.zeros((480, 640, 3), np.uint8)
    cv2.circle(scene, (500, 100), 15, (255, 60, 0), -1)  # 파란색(BGR)
    d = Detector(vision_cfg(tmp_path))
    spec = d.load_target("heart", [], hsv_lower=[100, 150, 120], hsv_upper=[130, 255, 255], min_area=100)
    found = d.find(scene, spec)
    assert len(found) == 1 and abs(found[0].x - 500 / 640) < 0.02


def test_missing_template_is_unusable(tmp_path):
    d = Detector(vision_cfg(tmp_path))
    spec = d.load_target("nothing", ["nope.png"])
    assert not spec.usable
    assert d.find(np.zeros((100, 100, 3), np.uint8), spec) == []


def test_nms_keeps_best():
    boxes = [(0, 0, 10, 10, 0.8), (1, 1, 10, 10, 0.9), (50, 50, 10, 10, 0.7)]
    kept = nms(boxes)
    assert (1, 1, 10, 10, 0.9) in kept and (50, 50, 10, 10, 0.7) in kept and len(kept) == 2


def test_korean_path_roundtrip(tmp_path):
    img = make_pattern()
    path = tmp_path / "한글폴더" / "골렘.png"
    assert imwrite_unicode(path, img)
    assert np.array_equal(imread_unicode(path), img)
