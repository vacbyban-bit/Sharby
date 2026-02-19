"""
Sharby - Input capture and injection using Win32 API.

Captures mouse/keyboard events via low-level hooks and injects
events on the receiving end using SendInput.
"""

import ctypes
import ctypes.wintypes as wintypes
import threading
import time
import logging
from typing import Callable, Optional
from dataclasses import dataclass

logger = logging.getLogger("sharby.input")

# ─── Win32 Constants ──────────────────────────────────────────────────────────

WH_MOUSE_LL = 14
WH_KEYBOARD_LL = 13

WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_RBUTTONDOWN = 0x0204
WM_RBUTTONUP = 0x0205
WM_MBUTTONDOWN = 0x0207
WM_MBUTTONUP = 0x0208
WM_MOUSEWHEEL = 0x020A
WM_MOUSEHWHEEL = 0x020E
WM_XBUTTONDOWN = 0x020B
WM_XBUTTONUP = 0x020C

WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_HWHEEL = 0x01000
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_XDOWN = 0x0080
MOUSEEVENTF_XUP = 0x0100

KEYEVENTF_KEYDOWN = 0x0000
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_SCANCODE = 0x0008

XBUTTON1 = 0x0001
XBUTTON2 = 0x0002

# This flag is set in MSLLHOOKSTRUCT.flags for injected events
LLMHF_INJECTED = 0x00000001
LLKHF_INJECTED = 0x00000010

# ─── Win32 Structures ─────────────────────────────────────────────────────────

class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", POINT),
        ("mouseData", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.c_long),
        ("dy", ctypes.c_long),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.DWORD),
        ("union", _INPUT_UNION),
    ]


# ─── Win32 API ────────────────────────────────────────────────────────────────

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
user32.SetWindowsHookExW.restype = ctypes.c_void_p

user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = ctypes.c_long

user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
user32.UnhookWindowsHookEx.restype = wintypes.BOOL

user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.GetMessageW.restype = wintypes.BOOL

user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.TranslateMessage.restype = wintypes.BOOL

user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.DispatchMessageW.restype = ctypes.c_long

user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostThreadMessageW.restype = wintypes.BOOL

user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT

user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
user32.SetCursorPos.restype = wintypes.BOOL

user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
user32.GetCursorPos.restype = wintypes.BOOL

user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetSystemMetrics.restype = ctypes.c_int

kernel32.GetCurrentThreadId.argtypes = []
kernel32.GetCurrentThreadId.restype = wintypes.DWORD

kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE

# ClipCursor to constrain/release cursor
user32.ClipCursor.argtypes = [ctypes.POINTER(wintypes.RECT)]
user32.ClipCursor.restype = wintypes.BOOL

WM_QUIT = 0x0012

# Extended key scan codes
EXTENDED_KEYS = {
    0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28,  # Page Up/Down, End, Home, Arrows
    0x2D, 0x2E,  # Insert, Delete
    0x5B, 0x5C,  # Win keys
    0x5D,  # Apps key
    0x6F,  # Numpad divide
    0x90,  # Num Lock
    0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5,  # L/R Shift, Ctrl, Alt
}


# ─── Mouse button mapping ─────────────────────────────────────────────────────

MOUSE_BUTTON_MAP = {
    WM_LBUTTONDOWN: ("left", "down"),
    WM_LBUTTONUP: ("left", "up"),
    WM_RBUTTONDOWN: ("right", "down"),
    WM_RBUTTONUP: ("right", "up"),
    WM_MBUTTONDOWN: ("middle", "down"),
    WM_MBUTTONUP: ("middle", "up"),
    WM_XBUTTONDOWN: ("x", "down"),
    WM_XBUTTONUP: ("x", "up"),
}

BUTTON_FLAGS = {
    ("left", "down"): MOUSEEVENTF_LEFTDOWN,
    ("left", "up"): MOUSEEVENTF_LEFTUP,
    ("right", "down"): MOUSEEVENTF_RIGHTDOWN,
    ("right", "up"): MOUSEEVENTF_RIGHTUP,
    ("middle", "down"): MOUSEEVENTF_MIDDLEDOWN,
    ("middle", "up"): MOUSEEVENTF_MIDDLEUP,
    ("x", "down"): MOUSEEVENTF_XDOWN,
    ("x", "up"): MOUSEEVENTF_XUP,
}


# ─── Input Capturer ───────────────────────────────────────────────────────────

class InputCapturer:
    """
    Captures mouse and keyboard events using low-level Win32 hooks.
    When capturing is active and should_block is True, events are consumed
    (not passed to the local system), effectively "stealing" input.
    """

    def __init__(self):
        self.on_mouse_move: Optional[Callable] = None
        self.on_mouse_click: Optional[Callable] = None
        self.on_mouse_scroll: Optional[Callable] = None
        self.on_key_event: Optional[Callable] = None

        self._mouse_hook = None
        self._keyboard_hook = None
        self._thread: Optional[threading.Thread] = None
        self._thread_id: Optional[int] = None
        self._running = False
        self._blocking = False  # When True, events are consumed (not passed through)

        # Keep references to prevent GC
        self._mouse_proc = HOOKPROC(self._mouse_hook_proc)
        self._keyboard_proc = HOOKPROC(self._keyboard_hook_proc)

    @property
    def blocking(self) -> bool:
        return self._blocking

    @blocking.setter
    def blocking(self, value: bool):
        self._blocking = value

    def start(self):
        """Start capturing input in a background thread."""
        if self._running:
            return

        self._running = True
        self._thread = threading.Thread(target=self._hook_thread, daemon=True, name="sharby-hooks")
        self._thread.start()

        # Wait for hooks to be installed
        timeout = 3.0
        start = time.time()
        while self._thread_id is None and time.time() - start < timeout:
            time.sleep(0.05)

        if self._thread_id is None:
            logger.error("Failed to install input hooks within timeout")
        else:
            logger.info("Input hooks installed successfully")

    def stop(self):
        """Stop capturing input."""
        self._running = False
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        if self._thread:
            self._thread.join(timeout=3.0)
        self._thread_id = None
        logger.info("Input hooks removed")

    def _hook_thread(self):
        """Thread that runs the Windows message loop for hooks."""
        self._thread_id = kernel32.GetCurrentThreadId()
        h_module = kernel32.GetModuleHandleW(None)

        self._mouse_hook = user32.SetWindowsHookExW(
            WH_MOUSE_LL, self._mouse_proc, h_module, 0
        )
        self._keyboard_hook = user32.SetWindowsHookExW(
            WH_KEYBOARD_LL, self._keyboard_proc, h_module, 0
        )

        if not self._mouse_hook or not self._keyboard_hook:
            logger.error("Failed to install hooks")
            self._running = False
            return

        # Message loop — required for low-level hooks to work
        msg = wintypes.MSG()
        while self._running:
            result = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if result == 0 or result == -1:
                break
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

        # Cleanup hooks
        if self._mouse_hook:
            user32.UnhookWindowsHookEx(self._mouse_hook)
            self._mouse_hook = None
        if self._keyboard_hook:
            user32.UnhookWindowsHookEx(self._keyboard_hook)
            self._keyboard_hook = None

    def _mouse_hook_proc(self, nCode: int, wParam: int, lParam: int) -> int:
        """Low-level mouse hook procedure."""
        if nCode >= 0:
            ms = ctypes.cast(lParam, ctypes.POINTER(MSLLHOOKSTRUCT)).contents

            # Don't capture events we injected ourselves
            if ms.flags & LLMHF_INJECTED:
                return user32.CallNextHookEx(self._mouse_hook, nCode, wParam, lParam)

            try:
                if wParam == WM_MOUSEMOVE:
                    if self.on_mouse_move:
                        self.on_mouse_move(ms.pt.x, ms.pt.y)

                elif wParam in (WM_MOUSEWHEEL, WM_MOUSEHWHEEL):
                    delta = ctypes.c_short(ms.mouseData >> 16).value
                    horizontal = (wParam == WM_MOUSEHWHEEL)
                    if self.on_mouse_scroll:
                        self.on_mouse_scroll(ms.pt.x, ms.pt.y, delta, horizontal)

                elif wParam in MOUSE_BUTTON_MAP:
                    button, action = MOUSE_BUTTON_MAP[wParam]
                    x_button = 0
                    if button == "x":
                        x_button = (ms.mouseData >> 16) & 0xFFFF
                    if self.on_mouse_click:
                        self.on_mouse_click(ms.pt.x, ms.pt.y, button, action, x_button)

            except Exception:
                logger.error("Error in mouse hook", exc_info=True)

            # Block the event if we're in blocking mode
            if self._blocking:
                return 1

        return user32.CallNextHookEx(self._mouse_hook, nCode, wParam, lParam)

    def _keyboard_hook_proc(self, nCode: int, wParam: int, lParam: int) -> int:
        """Low-level keyboard hook procedure."""
        if nCode >= 0:
            kb = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents

            # Don't capture injected events
            if kb.flags & LLKHF_INJECTED:
                return user32.CallNextHookEx(self._keyboard_hook, nCode, wParam, lParam)

            try:
                is_down = wParam in (WM_KEYDOWN, WM_SYSKEYDOWN)
                if self.on_key_event:
                    self.on_key_event(
                        vk_code=kb.vkCode,
                        scan_code=kb.scanCode,
                        is_down=is_down,
                        is_extended=(kb.flags & 0x01) != 0,
                    )
            except Exception:
                logger.error("Error in keyboard hook", exc_info=True)

            if self._blocking:
                return 1

        return user32.CallNextHookEx(self._keyboard_hook, nCode, wParam, lParam)


# ─── Input Injector ───────────────────────────────────────────────────────────

class InputInjector:
    """Injects mouse and keyboard events into the local system using SendInput."""

    def __init__(self):
        # Get screen dimensions for absolute coordinate conversion
        self.screen_width = user32.GetSystemMetrics(0)   # SM_CXSCREEN
        self.screen_height = user32.GetSystemMetrics(1)  # SM_CYSCREEN

    def move_mouse(self, x: int, y: int):
        """Move the mouse cursor to absolute coordinates."""
        user32.SetCursorPos(x, y)

    def click_mouse(self, button: str, action: str, x_button: int = 0):
        """Simulate a mouse button click."""
        flags = BUTTON_FLAGS.get((button, action), 0)
        if not flags:
            return

        inp = INPUT()
        inp.type = INPUT_MOUSE
        inp.union.mi.dwFlags = flags
        if button == "x":
            inp.union.mi.mouseData = x_button
        user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))

    def scroll_mouse(self, delta: int, horizontal: bool = False):
        """Simulate mouse wheel scrolling."""
        inp = INPUT()
        inp.type = INPUT_MOUSE
        inp.union.mi.dwFlags = MOUSEEVENTF_HWHEEL if horizontal else MOUSEEVENTF_WHEEL
        inp.union.mi.mouseData = delta & 0xFFFFFFFF  # cast to DWORD
        user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))

    def key_event(self, vk_code: int, scan_code: int, is_down: bool, is_extended: bool = False):
        """Simulate a keyboard event."""
        inp = INPUT()
        inp.type = INPUT_KEYBOARD
        inp.union.ki.wVk = vk_code
        inp.union.ki.wScan = scan_code

        flags = KEYEVENTF_KEYDOWN if is_down else KEYEVENTF_KEYUP
        if is_extended or vk_code in EXTENDED_KEYS:
            flags |= KEYEVENTF_EXTENDEDKEY

        inp.union.ki.dwFlags = flags
        user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))

    def release_all_keys(self):
        """Release all potentially held modifier keys to prevent stuck keys."""
        modifier_vks = [
            0x10, 0x11, 0x12,  # Shift, Ctrl, Alt
            0xA0, 0xA1,  # L/R Shift
            0xA2, 0xA3,  # L/R Ctrl
            0xA4, 0xA5,  # L/R Alt
            0x5B, 0x5C,  # Win keys
        ]
        for vk in modifier_vks:
            # Only release if the key is currently pressed
            if user32.GetAsyncKeyState(vk) & 0x8000:
                self.key_event(vk, 0, is_down=False)


def get_cursor_pos() -> tuple[int, int]:
    """Get the current cursor position."""
    pt = POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return (pt.x, pt.y)


def clip_cursor(rect: Optional[tuple[int, int, int, int]]):
    """
    Constrain the cursor to a rectangle, or release it.
    rect = (left, top, right, bottom) or None to release.
    """
    if rect is None:
        user32.ClipCursor(None)
    else:
        r = wintypes.RECT(*rect)
        user32.ClipCursor(ctypes.byref(r))
