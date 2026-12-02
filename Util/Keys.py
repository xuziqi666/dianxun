"""Key-combo parsing shared by hotkey capture, profile/variable hotkeys and key actions.

Canonical combos are lowercase, ``+``-joined, modifiers first in a fixed order,
for example ``ctrl+shift+s`` or ``f5``. Key names are compatible with pyautogui
so the same combo works with both Windows SendInput (via VK codes) and the
universal backend (via key names).
"""

MODIFIER_ORDER = ("ctrl", "alt", "shift", "win")
# name -> (virtual-key code, extended flag)
MODIFIER_VK = {
    "ctrl": (0xA2, False),
    "alt": (0xA4, False),
    "shift": (0xA0, False),
    "win": (0x5B, True),
}

_SPECIAL_VK = {
    "enter": (0x0D, False), "esc": (0x1B, False), "space": (0x20, False), "tab": (0x09, False),
    "backspace": (0x08, False), "delete": (0x2E, True), "insert": (0x2D, True),
    "home": (0x24, True), "end": (0x23, True), "pageup": (0x21, True), "pagedown": (0x22, True),
    "up": (0x26, True), "down": (0x28, True), "left": (0x25, True), "right": (0x27, True),
    "capslock": (0x14, False), "printscreen": (0x2C, False), "pause": (0x13, False),
    "numlock": (0x90, False), "apps": (0x5D, True),
    "-": (0xBD, False), "=": (0xBB, False), ",": (0xBC, False), ".": (0xBE, False),
    "/": (0xBF, False), ";": (0xBA, False), "'": (0xDE, False), "[": (0xDB, False),
    "]": (0xDD, False), "\\": (0xDC, False), "`": (0xC0, False),
}


def _build_key_table():
    table = dict(_SPECIAL_VK)
    for code in range(ord("a"), ord("z") + 1):
        table[chr(code)] = (ord(chr(code).upper()), False)
    for digit in range(10):
        table[str(digit)] = (ord(str(digit)), False)
        table[f"num{digit}"] = (0x60 + digit, False)
    for index in range(1, 25):
        table[f"f{index}"] = (0x70 + index - 1, False)
    return table


KEY_VK = _build_key_table()
VK_TO_NAME = {}
for _name, (_vk, _ext) in list(KEY_VK.items()) + list(MODIFIER_VK.items()):
    VK_TO_NAME.setdefault(_vk, _name)
# Right-hand / generic modifier virtual keys
VK_TO_NAME.update({0x11: "ctrl", 0xA3: "ctrl", 0x10: "shift", 0xA1: "shift",
                   0x12: "alt", 0xA5: "alt", 0x5C: "win"})

ALIASES = {
    "control": "ctrl", "lcontrol": "ctrl", "rcontrol": "ctrl", "lctrl": "ctrl", "rctrl": "ctrl",
    "ctrlright": "ctrl", "ctrlleft": "ctrl",
    "menu": "alt", "lmenu": "alt", "rmenu": "alt", "altright": "alt", "altleft": "alt", "option": "alt",
    "lshift": "shift", "rshift": "shift", "shiftright": "shift", "shiftleft": "shift",
    "lwin": "win", "rwin": "win", "cmd": "win", "super": "win", "meta": "win", "winleft": "win", "winright": "win",
    "return": "enter", "escape": "esc", "spacebar": "space", "back": "backspace",
    "del": "delete", "ins": "insert", "prior": "pageup", "next": "pagedown",
    "pgup": "pageup", "pgdn": "pagedown", "page_up": "pageup", "page_down": "pagedown",
    "capital": "capslock", "caps_lock": "capslock", "snapshot": "printscreen", "print_screen": "printscreen",
    "num_lock": "numlock", "arrowup": "up", "arrowdown": "down", "arrowleft": "left", "arrowright": "right",
    "oem_minus": "-", "oem_plus": "=", "oem_comma": ",", "oem_period": ".", "oem_2": "/",
    "oem_1": ";", "oem_7": "'", "oem_4": "[", "oem_6": "]", "oem_5": "\\", "oem_3": "`",
    "minus": "-", "equal": "=", "equals": "=", "comma": ",", "period": ".", "slash": "/",
    "semicolon": ";", "quote": "'", "bracketleft": "[", "bracketright": "]", "backslash": "\\", "grave": "`",
}
ALIASES.update({f"numpad{d}": f"num{d}" for d in range(10)})

_DISPLAY = {
    "ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "win": "Win", "esc": "Esc", "enter": "Enter",
    "space": "Space", "tab": "Tab", "backspace": "Backspace", "delete": "Delete", "insert": "Insert",
    "home": "Home", "end": "End", "pageup": "PgUp", "pagedown": "PgDn", "up": "↑", "down": "↓",
    "left": "←", "right": "→", "capslock": "CapsLock", "printscreen": "PrtSc", "pause": "Pause",
    "numlock": "NumLock", "apps": "Menu",
}


def canonical_token(token: str) -> str:
    text = str(token).strip().lower()
    return ALIASES.get(text, text)


def canonical_combo(text) -> str:
    """Lenient canonical form used to compare hotkeys; does not validate key names."""
    if not text:
        return ""
    tokens = [canonical_token(part) for part in str(text).split("+") if part.strip()]
    mods = [mod for mod in MODIFIER_ORDER if mod in tokens]
    rest = list(dict.fromkeys(token for token in tokens if token not in MODIFIER_ORDER))
    return "+".join(mods + rest)


def normalize_key_combo(text, label="按键组合", allow_empty=False) -> str:
    if text is None:
        text = ""
    if not isinstance(text, str):
        raise ValueError(f"{label}需要为字符串")
    combo = canonical_combo(text)
    if not combo:
        if allow_empty:
            return ""
        raise ValueError(f"{label}不能为空")
    tokens = combo.split("+")
    for token in tokens:
        if token not in MODIFIER_VK and token not in KEY_VK:
            raise ValueError(f"{label}包含不支持的按键：{token}")
    if len([token for token in tokens if token not in MODIFIER_VK]) > 1:
        raise ValueError(f"{label}只能包含一个主键")
    return combo


def parse_key_combo(text):
    """Return [(vk, name, extended)] with modifiers first, ready for EK events."""
    combo = normalize_key_combo(text)
    result = []
    for token in combo.split("+"):
        vk, extended = MODIFIER_VK.get(token) or KEY_VK[token]
        result.append((vk, token, 1 if extended else 0))
    return result


def format_key_combo(text) -> str:
    combo = canonical_combo(text)
    if not combo:
        return ""
    parts = []
    for token in combo.split("+"):
        if token in _DISPLAY:
            parts.append(_DISPLAY[token])
        elif token.startswith("num") and token[3:].isdigit():
            parts.append(f"Num{token[3:]}")
        elif len(token) == 1:
            parts.append(token.upper())
        else:
            parts.append(token.upper() if token.startswith("f") and token[1:].isdigit() else token.capitalize())
    return "+".join(parts)
