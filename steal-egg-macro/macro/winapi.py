"""윈도우 전용 저수준 기능 — ctypes 로 Windows API(user32.dll)를 직접 호출합니다.

(부가설명 : ctypes 는 파이썬 기본 라이브러리로, C 언어로 만든 DLL 함수를 파이썬에서 부를 수 있게 해줍니다.
 별도 설치 없이 키보드/마우스 입력 보내기, 창 찾기 같은 일을 할 수 있어요.)

이 파일은 리눅스/맥에서도 import 는 되도록 만들었습니다(테스트용). 실제 동작은 윈도우에서만 합니다.
"""

from __future__ import annotations

import ctypes
import sys
import time

from .keys import EXTENDED_KEYS, SCANCODES, VK_CODES, normalize_key

IS_WINDOWS = sys.platform == "win32"

# ---------------------------------------------------------------------------
# 윈도우 C 타입을 '크기가 고정된' ctypes 타입으로 정의
# (부가설명 : 윈도우 헤더에서 DWORD = 32비트 부호없는 정수, WORD = 16비트, LONG = 32비트 부호있는 정수.
#  ULONG_PTR 는 포인터 크기(64비트 윈도우에서 8바이트)라서 c_size_t 를 씁니다.)
# ---------------------------------------------------------------------------
LONG = ctypes.c_int32
DWORD = ctypes.c_uint32
WORD = ctypes.c_uint16
ULONG_PTR = ctypes.c_size_t
HWND = ctypes.c_void_p  # 창 핸들(창을 가리키는 번호)

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
SW_RESTORE = 9

# 창 찾기에서 제외할 창 종류(콘솔창, 윈도우 터미널, 파일 탐색기).
# 폴더 이름이나 명령창 제목에 "roblox" 가 들어가 있어도 엉뚱한 창을 잡지 않게 합니다.
_IGNORED_CLASSES = frozenset({
    "ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS", "PseudoConsoleWindow", "CabinetWClass",
})


# (부가설명 : ctypes.Structure 를 상속하고 _fields_ 에 (이름, 타입) 을 순서대로 적으면
#  C 언어의 struct 와 메모리 모양이 똑같은 파이썬 클래스가 됩니다. 순서/타입이 틀리면 입력이 안 먹혀요.)
class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", LONG), ("dy", LONG), ("mouseData", DWORD),
                ("dwFlags", DWORD), ("time", DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", WORD), ("wScan", WORD), ("dwFlags", DWORD),
                ("time", DWORD), ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", DWORD), ("wParamL", WORD), ("wParamH", WORD)]


class _INPUTUNION(ctypes.Union):
    # (부가설명 : Union = 여러 필드가 '같은 메모리'를 공유. 마우스/키보드 중 하나만 쓰는 C 구조를 흉내냅니다.)
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)  # inp.u.ki 대신 inp.ki 로 바로 접근 가능
    _fields_ = [("type", DWORD), ("u", _INPUTUNION)]


class RECT(ctypes.Structure):
    _fields_ = [("left", LONG), ("top", LONG), ("right", LONG), ("bottom", LONG)]


class POINT(ctypes.Structure):
    _fields_ = [("x", LONG), ("y", LONG)]


def keyboard_input(key: str, up: bool) -> INPUT:
    """키 하나를 누르거나(up=False) 떼는(up=True) INPUT 구조체를 만듭니다."""
    k = normalize_key(key)
    flags = KEYEVENTF_SCANCODE
    if up:
        flags |= KEYEVENTF_KEYUP  # (부가설명 : |= 는 비트 OR. 여러 '플래그'를 한 숫자에 겹쳐 담는 방법)
    if k in EXTENDED_KEYS:
        flags |= KEYEVENTF_EXTENDEDKEY
    return INPUT(type=INPUT_KEYBOARD,
                 ki=KEYBDINPUT(wVk=0, wScan=SCANCODES[k], dwFlags=flags, time=0, dwExtraInfo=0))


def mouse_input(flags: int, dx: int = 0, dy: int = 0) -> INPUT:
    return INPUT(type=INPUT_MOUSE,
                 mi=MOUSEINPUT(dx=dx, dy=dy, mouseData=0, dwFlags=flags, time=0, dwExtraInfo=0))


# ---------------------------------------------------------------------------
# DLL 함수 준비 (윈도우에서만)
# ---------------------------------------------------------------------------
if IS_WINDOWS:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    # (부가설명 : WINFUNCTYPE 은 '콜백 함수' 타입. 윈도우가 창을 하나 찾을 때마다 우리 파이썬 함수를 불러줍니다.)
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, HWND, ctypes.c_void_p)

    # (부가설명 : argtypes/restype 으로 '매개변수와 반환값 타입'을 알려주면 64비트 핸들이 잘리지 않습니다.)
    user32.SendInput.argtypes = (ctypes.c_uint, ctypes.POINTER(INPUT), ctypes.c_int)
    user32.SendInput.restype = ctypes.c_uint
    user32.EnumWindows.argtypes = (WNDENUMPROC, ctypes.c_void_p)
    user32.EnumWindows.restype = ctypes.c_bool
    user32.IsWindowVisible.argtypes = (HWND,)
    user32.IsWindow.argtypes = (HWND,)
    user32.IsIconic.argtypes = (HWND,)
    user32.GetWindowTextLengthW.argtypes = (HWND,)
    user32.GetWindowTextW.argtypes = (HWND, ctypes.c_wchar_p, ctypes.c_int)
    user32.GetClassNameW.argtypes = (HWND, ctypes.c_wchar_p, ctypes.c_int)
    user32.GetClientRect.argtypes = (HWND, ctypes.POINTER(RECT))
    user32.ClientToScreen.argtypes = (HWND, ctypes.POINTER(POINT))
    user32.SetForegroundWindow.argtypes = (HWND,)
    user32.ShowWindow.argtypes = (HWND, ctypes.c_int)
    user32.GetForegroundWindow.restype = HWND
    user32.SetCursorPos.argtypes = (ctypes.c_int, ctypes.c_int)
    user32.GetAsyncKeyState.argtypes = (ctypes.c_int,)
    user32.GetAsyncKeyState.restype = ctypes.c_short
    kernel32.GetConsoleWindow.restype = HWND
else:
    user32 = kernel32 = None


def _require_windows() -> None:
    if not IS_WINDOWS:
        raise OSError("이 기능은 윈도우에서만 동작합니다.")


def set_dpi_aware() -> None:
    """화면 배율(125%, 150% …)을 써도 좌표가 어긋나지 않게 '실제 픽셀' 좌표계를 쓰겠다고 선언."""
    if not IS_WINDOWS:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # 모니터별 DPI 인식
    except (AttributeError, OSError):
        try:
            user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass


def _send(*inputs: INPUT) -> None:
    # (부가설명 : (INPUT * n)(...) 는 'INPUT 이 n개 들어있는 C 배열'을 만드는 ctypes 문법)
    arr = (INPUT * len(inputs))(*inputs)
    user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))


def key_down(key: str) -> None:
    _require_windows()
    _send(keyboard_input(key, up=False))


def key_up(key: str) -> None:
    _require_windows()
    _send(keyboard_input(key, up=True))


def click_at(x: float, y: float, hold: float = 0.02) -> None:
    """화면 좌표 (x, y) 로 마우스를 옮기고 왼쪽 클릭."""
    _require_windows()
    user32.SetCursorPos(int(x), int(y))
    # 로블록스는 커서가 '움직였다'는 이벤트가 있어야 위치를 갱신해서, 1픽셀 흔들어 줍니다.
    _send(mouse_input(MOUSEEVENTF_MOVE, 1, 0))
    _send(mouse_input(MOUSEEVENTF_MOVE, -1, 0))
    _send(mouse_input(MOUSEEVENTF_LEFTDOWN))
    time.sleep(hold)
    _send(mouse_input(MOUSEEVENTF_LEFTUP))


def is_key_down(vk: int) -> bool:
    """지금 그 키가 눌려있는지 (단축키 감지용)."""
    if not IS_WINDOWS:
        return False
    # (부가설명 : & 0x8000 은 '맨 위 비트만 확인'. GetAsyncKeyState 는 눌린 상태를 그 비트에 담아 돌려줍니다.)
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


def vk_code(name: str) -> int:
    k = normalize_key(name)
    if k in VK_CODES:
        return VK_CODES[k]
    if len(k) == 1 and ("0" <= k <= "9" or "a" <= k <= "z"):
        return ord(k.upper())  # 'A' = 0x41 … VK 코드는 대문자 아스키 값과 같음
    raise KeyError(f"단축키로 쓸 수 없는 키 이름입니다: {name!r} (F1~F12 권장)")


def list_windows() -> list[tuple[int, str, str]]:
    """보이는 창 목록을 (핸들, 제목, 클래스이름) 으로 돌려줍니다."""
    _require_windows()
    found: list[tuple[int, str, str]] = []

    def _callback(hwnd, _lparam):
        if hwnd and user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            if n > 0:
                title = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, title, n + 1)
                cls = ctypes.create_unicode_buffer(256)
                user32.GetClassNameW(hwnd, cls, 256)
                found.append((hwnd, title.value, cls.value))
        return True  # True = 계속 찾기

    user32.EnumWindows(WNDENUMPROC(_callback), None)
    return found


def find_window(title: str, window_class: str = "") -> int | None:
    """제목이 정확히 같은 창을 먼저, 없으면 제목에 포함된 창 중 제목이 가장 짧은 창을 찾습니다."""
    console = kernel32.GetConsoleWindow() if IS_WINDOWS else None
    want = title.lower()
    exact: list[int] = []
    partial: list[tuple[int, int]] = []
    for hwnd, text, cls in list_windows():
        if hwnd == console or cls in _IGNORED_CLASSES:
            continue
        if window_class and cls != window_class:
            continue
        low = text.lower()
        if low == want:
            exact.append(hwnd)
        elif want in low:
            partial.append((len(text), hwnd))
    if exact:
        return exact[0]
    if partial:
        return min(partial)[1]  # (부가설명 : 튜플은 첫 값(제목 길이)부터 비교 → 가장 짧은 제목)
    return None


def is_window(hwnd: int) -> bool:
    return bool(IS_WINDOWS and hwnd and user32.IsWindow(hwnd))


def client_rect(hwnd: int) -> tuple[int, int, int, int]:
    """창의 '내용 영역'(제목줄/테두리 제외)을 화면 좌표 (left, top, width, height) 로."""
    _require_windows()
    rect = RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rect))
    # (부가설명 : byref = C 함수에 '이 변수의 주소'를 넘김. 함수가 그 변수 안에 결과를 채워 넣어줍니다.)
    pt = POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    return pt.x, pt.y, rect.right - rect.left, rect.bottom - rect.top


def focus_window(hwnd: int) -> bool:
    """게임 창을 맨 앞으로. 로블록스는 맨 앞에 있는 창에만 입력이 들어갑니다."""
    _require_windows()
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)  # 최소화 해제
    if user32.GetForegroundWindow() == hwnd:
        return True
    # 윈도우는 다른 프로그램이 창을 마음대로 앞으로 가져오는 걸 막는데,
    # Alt 키를 한 번 눌렀다 떼면 허용됩니다(잘 알려진 우회 방법).
    _send(keyboard_input("alt", up=False), keyboard_input("alt", up=True))
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.15)
    return user32.GetForegroundWindow() == hwnd
