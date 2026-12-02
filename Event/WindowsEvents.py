import ctypes
from ctypes import wintypes
import struct

import win32api
import win32con
from loguru import logger

from Event.Event import Event

user32 = ctypes.windll.user32

# QApplication selects per-monitor DPI awareness; setting the legacy process
# mode here prevents Qt from using the correct scaling context.
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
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
    _anonymous_ = ("_union",)
    _fields_ = [
        ("type", wintypes.DWORD),
        ("_union", _INPUT_UNION),
    ]


user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
user32.SendInput.restype = wintypes.UINT


def get_monitor_count():
    return max(1, int(user32.GetSystemMetrics(win32con.SM_CMONITORS)))


def is_multiple_monitor():
    return get_monitor_count() > 1


def get_screen_size():
    mode = win32api.EnumDisplaySettings(None, win32con.ENUM_CURRENT_SETTINGS)
    return int(mode.PelsWidth), int(mode.PelsHeight)


# Module-level snapshots kept for backward compatibility with older imports.
numofmonitors = get_monitor_count()
SW, SH = get_screen_size()


def _send_inputs(items):
    if not items:
        return 0
    array_type = INPUT * len(items)
    buf = array_type(*items)
    sent = user32.SendInput(len(items), buf, ctypes.sizeof(INPUT))
    if sent != len(items):
        error = ctypes.get_last_error()
        logger.debug(f"SendInput sent {sent}/{len(items)} events (last_error={error})")
    return sent


def send_mouse_input(flags, dx=0, dy=0, mouse_data=0):
    data = mouse_data & 0xFFFFFFFF
    item = INPUT(
        type=INPUT_MOUSE,
        mi=MOUSEINPUT(dx=int(dx), dy=int(dy), mouseData=data, dwFlags=flags, time=0, dwExtraInfo=0),
    )
    return _send_inputs([item])


def send_key_input(vk_code, key_up=False, extended=False):
    flags = (KEYEVENTF_EXTENDEDKEY if extended else 0) | (KEYEVENTF_KEYUP if key_up else 0)
    item = INPUT(
        type=INPUT_KEYBOARD,
        ki=KEYBDINPUT(wVk=int(vk_code), wScan=0, dwFlags=flags, time=0, dwExtraInfo=0),
    )
    return _send_inputs([item])


def send_unicode_text(text):
    """Send Unicode text directly via SendInput without modifying the clipboard."""
    if not text:
        return 0
    normalized = str(text).replace("\r\n", "\n").replace("\r", "\n")
    items = []
    for char in normalized:
        if char == "\n":
            items.append(INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=win32con.VK_RETURN, wScan=0, dwFlags=0, time=0, dwExtraInfo=0)))
            items.append(INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=win32con.VK_RETURN, wScan=0, dwFlags=KEYEVENTF_KEYUP, time=0, dwExtraInfo=0)))
            continue
        encoded = char.encode("utf-16-le")
        for (unit,) in struct.iter_unpack("<H", encoded):
            items.append(INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=0, wScan=unit, dwFlags=KEYEVENTF_UNICODE, time=0, dwExtraInfo=0)))
            items.append(INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=0, wScan=unit, dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, time=0, dwExtraInfo=0)))
    return _send_inputs(items)


class WindowsEvent(Event):
    # pos 为包含横纵坐标的元组；int 为绝对坐标，float 为相对坐标
    def changepos(self, pos: tuple):
        if self.event_type == 'EM':
            sw, sh = get_screen_size()
            x, y = pos
            if isinstance(x, int):
                self.action[0] = int(x * 65535 / sw)
            else:
                self.action[0] = int(x * 65535)
            if isinstance(y, int):
                self.action[1] = int(y * 65535 / sh)
            else:
                self.action[1] = int(y * 65535)

    def execute(self, thd=None):
        self.sleep(thd)

        if self.event_type == 'EM':
            x, y = self.action
            if isinstance(x, str) and x.endswith('%'):
                x = float(x[:-1])
            if isinstance(y, str) and y.endswith('%'):
                y = float(y[:-1])

            if self.action == [-1, -1]:
                pass
            elif isinstance(x, int) and isinstance(y, int):
                win32api.SetCursorPos([x, y])
            else:
                nx = int(x * 65535)
                ny = int(y * 65535)
                send_mouse_input(win32con.MOUSEEVENTF_ABSOLUTE | win32con.MOUSEEVENTF_MOVE, nx, ny)

            mouse_actions = {
                'mouse left down': (win32con.MOUSEEVENTF_LEFTDOWN, 0),
                'mouse left up': (win32con.MOUSEEVENTF_LEFTUP, 0),
                'mouse right down': (win32con.MOUSEEVENTF_RIGHTDOWN, 0),
                'mouse right up': (win32con.MOUSEEVENTF_RIGHTUP, 0),
                'mouse middle down': (win32con.MOUSEEVENTF_MIDDLEDOWN, 0),
                'mouse middle up': (win32con.MOUSEEVENTF_MIDDLEUP, 0),
                'mouse wheel up': (win32con.MOUSEEVENTF_WHEEL, win32con.WHEEL_DELTA),
                'mouse wheel down': (win32con.MOUSEEVENTF_WHEEL, -win32con.WHEEL_DELTA),
            }
            if self.action_type in mouse_actions:
                flags, data = mouse_actions[self.action_type]
                send_mouse_input(flags, mouse_data=data)
            elif self.action_type != 'mouse move':
                logger.warning('Unknown mouse event:%s' % self.action_type)

        elif self.event_type == 'EK':
            key_code, key_name, extended = self.action
            if self.action_type == 'key down':
                send_key_input(key_code, key_up=False, extended=bool(extended))
            elif self.action_type == 'key up':
                send_key_input(key_code, key_up=True, extended=bool(extended))
            else:
                logger.warning('Unknown keyboard event: %s' % self.action_type)

        elif self.event_type == 'EX':
            if self.action_type == 'input':
                send_unicode_text(self.action)
            else:
                logger.warning('Unknown extra event:%s' % self.action_type)
