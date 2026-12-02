"""Locate target windows and map profile coordinates to physical screen pixels.

Coordinate modes:
- ``screen``: point x/y are absolute physical screen pixels.
- ``window``: point x/y are pixel offsets from the target window's client-area origin.
- ``window_ratio``: like ``window`` but recorded at ``ref_width`` x ``ref_height`` and
  scaled proportionally to the window's current client size.
"""
import ctypes
from ctypes import wintypes
from dataclasses import dataclass, field
import os
from pathlib import Path
import time
from typing import Optional, Tuple

COORD_MODE_LABELS = {"screen": "屏幕坐标", "window": "窗口相对坐标", "window_ratio": "窗口等比缩放"}
POSITIONAL_ACTIONS = ("click", "wheel")
GA_ROOT = 2


def _win32():
    try:
        import win32gui
        import win32process
        return win32gui, win32process
    except ImportError:
        return None, None


def process_name_for_hwnd(hwnd) -> str:
    win32gui, win32process = _win32()
    if not win32gui or not hwnd:
        return ""
    try:
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        return process_name_for_pid(pid)
    except Exception:
        return ""


def process_name_for_pid(pid) -> str:
    if not pid:
        return ""
    try:
        kernel32 = ctypes.windll.kernel32
    except AttributeError:
        return ""
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return Path(buf.value).name
    finally:
        kernel32.CloseHandle(handle)
    return ""


def client_rect(hwnd) -> Optional[Tuple[int, int, int, int]]:
    """Return (left, top, width, height) of the client area in physical screen pixels."""
    win32gui, _ = _win32()
    if not win32gui or not hwnd:
        return None
    try:
        if not win32gui.IsWindow(hwnd) or win32gui.IsIconic(hwnd):
            return None
        left, top, right, bottom = win32gui.GetClientRect(hwnd)
        width, height = right - left, bottom - top
        if width <= 0 or height <= 0:
            return None
        x, y = win32gui.ClientToScreen(hwnd, (0, 0))
        return int(x), int(y), int(width), int(height)
    except Exception:
        return None


def window_info(hwnd) -> Optional[dict]:
    win32gui, _ = _win32()
    if not win32gui or not hwnd:
        return None
    try:
        return {
            "hwnd": int(hwnd),
            "title": win32gui.GetWindowText(hwnd) or "",
            "process": process_name_for_hwnd(hwnd),
            "rect": client_rect(hwnd),
        }
    except Exception:
        return None


def window_at_point(x, y) -> Optional[dict]:
    win32gui, _ = _win32()
    if not win32gui:
        return None
    try:
        hwnd = win32gui.WindowFromPoint((int(x), int(y)))
        if not hwnd:
            return None
        root = win32gui.GetAncestor(hwnd, GA_ROOT) or hwnd
        return window_info(root)
    except Exception:
        return None


def _matches_process(actual: str, expected: str) -> bool:
    actual, expected = (actual or "").lower(), (expected or "").lower()
    if not expected:
        return True
    return actual == expected or (not expected.endswith(".exe") and actual == expected + ".exe")


def find_window(title: str = "", process: str = "", hint: Optional[int] = None) -> Optional[int]:
    """Find the best visible top-level window matching the saved title/process."""
    win32gui, win32process = _win32()
    if not win32gui or (not title and not process):
        return None
    own_pid = os.getpid()

    def acceptable(hwnd):
        try:
            if not win32gui.IsWindow(hwnd) or not win32gui.IsWindowVisible(hwnd):
                return None
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            if pid == own_pid:
                return None
            text = win32gui.GetWindowText(hwnd) or ""
            proc = process_name_for_pid(pid) if process else ""
        except Exception:
            return None
        if process and not _matches_process(proc, process):
            return None
        score = 0
        if title:
            if text == title:
                score = 3
            elif title.lower() in text.lower():
                score = 2
            elif not process:
                return None
        if not text and not process:
            return None
        return score

    if hint:
        hint_score = acceptable(hint)
        if hint_score is not None:
            return int(hint)

    candidates = []

    def callback(hwnd, _):
        score = acceptable(hwnd)
        if score is not None:
            candidates.append((score, len(candidates), hwnd))
        return True

    try:
        win32gui.EnumWindows(callback, None)
    except Exception:
        return None
    if not candidates:
        return None
    # Highest score first; EnumWindows order is top-most first for ties.
    candidates.sort(key=lambda item: (-item[0], item[1]))
    return int(candidates[0][2])


@dataclass
class CoordinateMapper:
    mode: str = "screen"
    title: str = ""
    process: str = ""
    ref_width: int = 0
    ref_height: int = 0
    hwnd_hint: Optional[int] = None
    cache_seconds: float = 0.5
    _cached_hwnd: Optional[int] = field(default=None, repr=False, compare=False)
    _cached_at: float = field(default=0.0, repr=False, compare=False)

    @classmethod
    def from_profile(cls, profile: dict, hwnd_hint: Optional[int] = None) -> "CoordinateMapper":
        return cls(
            mode=profile.get("coord_mode", "screen") or "screen",
            title=profile.get("target_title", "") or "",
            process=profile.get("target_process", "") or "",
            ref_width=int(profile.get("ref_width", 0) or 0),
            ref_height=int(profile.get("ref_height", 0) or 0),
            hwnd_hint=hwnd_hint,
        )

    @property
    def requires_window(self) -> bool:
        return self.mode != "screen"

    def signature(self):
        return (self.mode, self.title, self.process, self.ref_width, self.ref_height)

    def window_rect(self) -> Optional[Tuple[int, int, int, int]]:
        if not self.requires_window:
            return None
        now = time.monotonic()
        hwnd = self._cached_hwnd
        if hwnd is None or now - self._cached_at > self.cache_seconds:
            hwnd = find_window(self.title, self.process, hint=self.hwnd_hint or self._cached_hwnd)
            self._cached_hwnd = hwnd
            self._cached_at = now
        rect = client_rect(hwnd) if hwnd else None
        if rect is None and hwnd is not None:
            # Window closed or minimized: force a fresh lookup next time.
            self._cached_hwnd = None
        return rect

    def available(self) -> bool:
        return not self.requires_window or self.window_rect() is not None

    def _scale(self, rect):
        _, _, width, height = rect
        if self.mode == "window_ratio" and self.ref_width > 0 and self.ref_height > 0:
            return width / self.ref_width, height / self.ref_height
        return 1.0, 1.0

    def to_screen(self, x, y) -> Optional[Tuple[int, int]]:
        if not self.requires_window:
            return int(x), int(y)
        rect = self.window_rect()
        if rect is None:
            return None
        sx, sy = self._scale(rect)
        return rect[0] + int(round(x * sx)), rect[1] + int(round(y * sy))

    def to_profile(self, screen_x, screen_y) -> Optional[Tuple[int, int]]:
        if not self.requires_window:
            return int(screen_x), int(screen_y)
        rect = self.window_rect()
        if rect is None:
            return None
        sx, sy = self._scale(rect)
        return int(round((screen_x - rect[0]) / sx)), int(round((screen_y - rect[1]) / sy))
