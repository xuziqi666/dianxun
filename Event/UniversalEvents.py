import pyautogui
from Event.Event import Event
from loguru import logger


def get_screen_size():
    size = pyautogui.size()
    return int(size[0]), int(size[1])


def is_multiple_monitor():
    return False


SW, SH = get_screen_size()


class UniversalEvent(Event):
    # pos 为包含横纵坐标的元组；int 为绝对坐标，float 为相对坐标
    def changepos(self, pos: tuple):
        if self.event_type == 'EM':
            sw, sh = get_screen_size()
            x, y = pos
            if isinstance(x, int):
                self.action[0] = x
            else:
                self.action[0] = int(x * sw)
            if isinstance(y, int):
                self.action[1] = y
            else:
                self.action[1] = int(y * sh)

    def execute(self, thd=None):
        self.sleep(thd)

        if self.event_type == 'EM':
            sw, sh = get_screen_size()
            x, y = self.action
            if isinstance(x, str) and x.endswith('%'):
                x = float(x[:-1])
            if isinstance(y, str) and y.endswith('%'):
                y = float(y[:-1])

            if self.action == [-1, -1]:
                pass
            else:
                if not isinstance(x, int):
                    x = int(x * sw)
                if not isinstance(y, int):
                    y = int(y * sh)
                pyautogui.moveTo(x, y)

            if self.action_type == 'mouse left down':
                pyautogui.mouseDown(button='left')
            elif self.action_type == 'mouse left up':
                pyautogui.mouseUp(button='left')
            elif self.action_type == 'mouse right down':
                pyautogui.mouseDown(button='right')
            elif self.action_type == 'mouse right up':
                pyautogui.mouseUp(button='right')
            elif self.action_type == 'mouse middle down':
                pyautogui.mouseDown(button='middle')
            elif self.action_type == 'mouse middle up':
                pyautogui.mouseUp(button='middle')
            elif self.action_type == 'mouse wheel up':
                pyautogui.scroll(1)
            elif self.action_type == 'mouse wheel down':
                pyautogui.scroll(-1)
            elif self.action_type == 'mouse move':
                pass
            else:
                logger.warning('Unknown mouse event:%s' % self.action_type)

        elif self.event_type == 'EK':
            key_code, key_name, extended = self.action

            if self.action_type == 'key down':
                pyautogui.keyDown(key_name)
            elif self.action_type == 'key up':
                pyautogui.keyUp(key_name)
            else:
                logger.warning('Unknown keyboard event: %s' % self.action_type)

        elif self.event_type == 'EX':
            if self.action_type == 'input':
                pyautogui.write(self.action)
            else:
                logger.warning('Unknown extra event:%s' % self.action_type)
