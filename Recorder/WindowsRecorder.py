import collections
from winreg import HKEY_CURRENT_USER, KEY_READ, OpenKey, QueryValueEx

import pyWinhook
from pyWinhook import HookConstants, cpyHook
from pyWinhook.HookManager import KeyboardEvent
import win32api
from loguru import logger

from Event import get_screen_size, is_multiple_monitor
import Recorder.globals as globalv


def _read_swap_mouse_buttons():
    try:
        with OpenKey(HKEY_CURRENT_USER, r'Control Panel\Mouse', 0, KEY_READ) as key:
            return QueryValueEx(key, 'SwapMouseButtons')[0] == '1'
    except OSError:
        return False


swapmousebuttons = _read_swap_mouse_buttons()

msgdic = {0x0201: 'mouse left down', 0x0202: 'mouse left up',
          0x0204: 'mouse right down', 0x0205: 'mouse right up',
          0x0200: 'mouse move',
          0x0207: 'mouse middle down', 0x0208: 'mouse middle up',
          0x020a: 'mouse wheel',
          0x020b: 'mouse x down', 0x020c: 'mouse x up'}
datadic = {0x10000: 'x1', 0x20000: 'x2'}
MyMouseEvent = collections.namedtuple("MyMouseEvent", ["MessageName"])

record_signals = globalv.RecordSignal()

keyboard_event: KeyboardEvent
_hook_manager = None
_mouse_hook_installed = False


def get_mouse_event(event):
    action_type = event.MessageName
    if action_type == 'mouse wheel':
        action_type += ' up' if event.Wheel == 1 else ' down'
    elif action_type in globalv.swapmousemap and swapmousebuttons:
        action_type = globalv.swapmousemap[action_type]
    all_messages = ('mouse left down', 'mouse left up', 'mouse right down', 'mouse right up', 'mouse move',
                    'mouse middle down', 'mouse middle up', 'mouse wheel up', 'mouse wheel down',
                    'mouse x1 down', 'mouse x1 up', 'mouse x2 down', 'mouse x2 up')
    if action_type not in all_messages:
        return True

    pos = win32api.GetCursorPos()

    delay = globalv.current_ts() - globalv.latest_time
    mouse_move_interval_ms = globalv.mouse_interval_ms or 999999

    if action_type == 'mouse move' and delay < mouse_move_interval_ms:
        return True

    if globalv.latest_time < 0:
        delay = 0
    globalv.latest_time = globalv.current_ts()

    record_signals.cursor_pos_change.emit(pos)
    if not is_multiple_monitor():
        sw, sh = get_screen_size()
        x, y = pos
        pos = (x / sw, y / sh)

    sevent = globalv.ScriptEvent({
        'delay': delay,
        'event_type': 'EM',
        'action_type': action_type,
        'action': pos
    })
    record_signals.event_signal.emit(sevent)
    return True


def get_keyboard_event(event):
    action_type = event.MessageName.replace(' sys ', ' ')

    if action_type == 'key down':
        global keyboard_event
        keyboard_event = event

    if action_type not in ('key down', 'key up'):
        return True

    key_info = (event.KeyID, event.Key, event.Extended)

    delay = globalv.current_ts() - globalv.latest_time
    if globalv.latest_time < 0:
        delay = 0
    globalv.latest_time = globalv.current_ts()

    sevent = globalv.ScriptEvent({
        'delay': delay,
        'event_type': 'EK',
        'action_type': action_type,
        'action': key_info
    })
    record_signals.event_signal.emit(sevent)
    return True


def mouse_handler(msg, x, y, data, flags, time, hwnd, window_name):
    try:
        name = msgdic[msg]
        if name == 'mouse wheel':
            name = name + (' up' if data > 0 else ' down')
        elif name in ['mouse x down', 'mouse x up']:
            name = name.replace('x', datadic[data])
        get_mouse_event(MyMouseEvent(name))
    except KeyError as e:
        logger.debug('Unknown mouse event, keyid {0}'.format(e))
    finally:
        return True


def register_hm():
    return pyWinhook.HookManager()


def setuphook(commandline=False):
    global _hook_manager, _mouse_hook_installed
    unhook()
    hm = pyWinhook.HookManager()
    if not commandline:
        # 使用一般的HookMouse无法捕获鼠标侧键操作，因此采用cpyHook捕获鼠标操作
        cpyHook.cSetHook(HookConstants.WH_MOUSE_LL, mouse_handler)
        _mouse_hook_installed = True
    hm.KeyAll = get_keyboard_event
    hm.HookKeyboard()
    _hook_manager = hm


def unhook():
    global _hook_manager, _mouse_hook_installed
    if _mouse_hook_installed:
        try:
            cpyHook.cUnhook(HookConstants.WH_MOUSE_LL)
        except Exception as exc:
            logger.debug(f'Failed to unhook mouse: {exc}')
        _mouse_hook_installed = False
    if _hook_manager is not None:
        try:
            _hook_manager.UnhookKeyboard()
        except Exception as exc:
            logger.debug(f'Failed to unhook keyboard: {exc}')
        _hook_manager = None
