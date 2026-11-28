"""키 이름 → 각 플랫폼(윈도우 / 안드로이드)에서 쓰는 코드 번호 변환표.

(부가설명 : 사람이 쓰기 편한 "w", "1", "esc" 같은 이름을 설정 파일에 적고,
 실제로 키를 보낼 때 이 표를 보고 숫자 코드로 바꿉니다. 이런 걸 '룩업 테이블'이라고 해요.)
"""

from __future__ import annotations

# (부가설명 : dict[str, int] 는 "키는 문자열, 값은 정수인 딕셔너리"라는 타입 힌트.
#  파이썬은 실행할 때 타입을 검사하지 않지만, 읽는 사람과 편집기(VS Code 등)가 이해하기 쉬워집니다.)
SCANCODES: dict[str, int] = {
    # 윈도우 '스캔코드'(set 1) = 키보드 하드웨어가 보내는 번호.
    # 로블록스는 가상키(VK) 보다 스캔코드로 보낸 입력을 훨씬 잘 받습니다.
    "esc": 0x01,
    "1": 0x02, "2": 0x03, "3": 0x04, "4": 0x05, "5": 0x06,
    "6": 0x07, "7": 0x08, "8": 0x09, "9": 0x0A, "0": 0x0B,
    "-": 0x0C, "=": 0x0D, "backspace": 0x0E, "tab": 0x0F,
    "q": 0x10, "w": 0x11, "e": 0x12, "r": 0x13, "t": 0x14,
    "y": 0x15, "u": 0x16, "i": 0x17, "o": 0x18, "p": 0x19,
    "[": 0x1A, "]": 0x1B, "enter": 0x1C, "ctrl": 0x1D,
    "a": 0x1E, "s": 0x1F, "d": 0x20, "f": 0x21, "g": 0x22,
    "h": 0x23, "j": 0x24, "k": 0x25, "l": 0x26,
    ";": 0x27, "'": 0x28, "`": 0x29, "shift": 0x2A, "\\": 0x2B,
    "z": 0x2C, "x": 0x2D, "c": 0x2E, "v": 0x2F, "b": 0x30, "n": 0x31, "m": 0x32,
    ",": 0x33, ".": 0x34, "/": 0x35, "alt": 0x38, "space": 0x39,
    "f1": 0x3B, "f2": 0x3C, "f3": 0x3D, "f4": 0x3E, "f5": 0x3F,
    "f6": 0x40, "f7": 0x41, "f8": 0x42, "f9": 0x43, "f10": 0x44,
    "f11": 0x57, "f12": 0x58,
    "up": 0x48, "left": 0x4B, "right": 0x4D, "down": 0x50,
}

# 방향키는 '확장 키'라서 보낼 때 표시(플래그)를 하나 더 붙여야 합니다.
# (부가설명 : frozenset = 바꿀 수 없는 집합. "in" 검사가 리스트보다 빠르고, 실수로 수정될 일이 없어요.)
EXTENDED_KEYS = frozenset({"up", "left", "right", "down"})

# 단축키(F8 등)가 눌렸는지 '확인'할 때 쓰는 윈도우 가상키(VK) 코드.
VK_CODES: dict[str, int] = {f"f{i}": 0x6F + i for i in range(1, 13)}
# (부가설명 : 위 줄은 '딕셔너리 컴프리헨션'. f1=0x70, f2=0x71 ... f12=0x7B 를 한 줄로 만듭니다.)
VK_CODES.update({
    "pause": 0x13, "scrolllock": 0x91, "insert": 0x2D, "delete": 0x2E,
    "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
})

# 안드로이드(LD플레이어) 키 이름. 숫자/영문자는 아래 함수에서 자동 처리합니다.
ANDROID_SPECIAL: dict[str, str] = {
    "esc": "ESCAPE", "enter": "ENTER", "space": "SPACE", "tab": "TAB",
    "backspace": "DEL", "shift": "SHIFT_LEFT", "ctrl": "CTRL_LEFT", "alt": "ALT_LEFT",
    "up": "DPAD_UP", "down": "DPAD_DOWN", "left": "DPAD_LEFT", "right": "DPAD_RIGHT",
    "back": "BACK", "home": "HOME",
}


def normalize_key(key: str) -> str:
    """'  W ' → 'w' 처럼 공백을 지우고 소문자로 맞춥니다."""
    return str(key).strip().lower()


def android_keycode(key: str) -> str:
    """'1' → 'KEYCODE_1', 'esc' → 'KEYCODE_ESCAPE' 처럼 안드로이드 키 이름으로 바꿉니다."""
    k = normalize_key(key)
    if len(k) == 1 and ("0" <= k <= "9" or "a" <= k <= "z"):
        return f"KEYCODE_{k.upper()}"
    if k in ANDROID_SPECIAL:
        return f"KEYCODE_{ANDROID_SPECIAL[k]}"
    if k.startswith("f") and k[1:].isdigit() and 1 <= int(k[1:]) <= 12:
        return f"KEYCODE_{k.upper()}"
    # (부가설명 : raise = 오류를 일부러 발생시켜서 "이건 잘못됐어"라고 호출한 쪽에 알리는 문법)
    raise KeyError(f"안드로이드 키로 바꿀 수 없는 키 이름입니다: {key!r}")
