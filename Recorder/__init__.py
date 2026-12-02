from platform import system
from PySide6.QtCore import Slot
import Recorder.globals as _recorder_globals
import Recorder.globals  # keep Recorder.globals attribute accessible

if system() == 'Windows':
    import Recorder.WindowsRecorder as _Recorder
    _recorder_globals.key_combination_trigger = ['lwin', 'lshift', 'rshift', 'lcontrol', 'rcontrol', 'lmenu', 'rmenu']
elif system() in ['Linux', 'Darwin']:
    import Recorder.UniversalRecorder as _Recorder
    _recorder_globals.key_combination_trigger = ['win', 'shiftright', 'shift', 'ctrlright', 'ctrl', 'altright', 'alt']
else:
    raise OSError("Unsupported platform '{}'".format(system()))

setuphook = _Recorder.setuphook
unhook = _Recorder.unhook


# 捕获到事件后调用函数
def set_callback(callback):
    _Recorder.record_signals.event_signal.connect(callback)


def set_cursor_pose_change(callback):
    _Recorder.record_signals.cursor_pos_change.connect(callback)


def dispose():
    try:
        _Recorder.record_signals.event_signal.disconnect()
    except RuntimeError:
        pass
    try:
        _Recorder.record_signals.cursor_pos_change.disconnect()
    except RuntimeError:
        pass
    _Recorder.unhook()


# 槽函数:改变鼠标精度
@Slot(int)
def set_interval(value):
    _recorder_globals.mouse_interval_ms = value
