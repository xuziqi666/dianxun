"""Validation shared by local plans, imports and the point editor."""
from dataclasses import asdict

from Util.Keys import canonical_combo, normalize_key_combo
from Util.MultiClickClass import ClickPoint
from Util.WindowTarget import COORD_MODE_LABELS


BUTTON_LABELS = {"Left": "左键", "Right": "右键", "Middle": "中键"}
CLICK_LABELS = {"Single": "单击", "Double": "双击"}
MODE_LABELS = {"Sequential": "按列表顺序", "Parallel": "各点独立计时", "Random": "随机选择点位"}
ACTION_KIND_LABELS = {
    "click": "鼠标点击",
    "key": "键盘按键",
    "wheel": "鼠标滚轮",
    "text": "文本输入",
    "script": "运行脚本",
}


def integer(value, label, minimum=0, maximum=2147483647):
    if isinstance(value, bool):
        raise ValueError(f"{label}需要填写整数")
    try:
        result = int(value)
        if isinstance(value, float) and value != result:
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"{label}需要填写整数") from None
    if not minimum <= result <= maximum:
        raise ValueError(f"{label}需要在 {minimum}～{maximum} 之间")
    return result


def number(value, label, minimum=0.0, maximum=1000.0):
    if isinstance(value, bool):
        raise ValueError(f"{label}需要填写数字")
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"{label}需要填写数字") from None
    if not minimum <= result <= maximum:
        raise ValueError(f"{label}需要在 {minimum}～{maximum} 之间")
    return round(result, 4)


def boolean(value, label):
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        if value.lower() in ("true", "1", "yes", "on"):
            return True
        if value.lower() in ("false", "0", "no", "off"):
            return False
    if value in (0, 1):
        return bool(value)
    raise ValueError(f"{label}需要为 true 或 false")


def choice(value, values, label):
    reverse = {text: key for key, text in values.items()}
    result = reverse.get(value, value) if isinstance(value, str) else None
    if result not in values:
        raise ValueError(f"{label}无效：{value}")
    return result


def normalize_hotkey(value):
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError("快捷键需要为字符串")
    return canonical_combo(value)


def normalize_point(data, index=1):
    if not isinstance(data, dict):
        raise ValueError(f"第 {index} 个点位需要是一个对象")
    label = f"第 {index} 个点位"
    name = data.get("name", f"点位 {index}")
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f"{label}名称不能为空")
    base = data.get("interval_ms", 1000)
    # Zero was used by older versions as the "use interval_ms" sentinel.
    # Keep that migration while validating explicit negative/non-integer values.
    low = integer(data.get("interval_min_ms") or base, f"{label}最小间隔", 1, 999999)
    high = integer(data.get("interval_max_ms") or base, f"{label}最大间隔", low, 999999)
    jitter = integer(data.get("jitter_px", 0), f"{label}随机偏移", 0, 500)
    hold = integer(data.get("hold_ms", 0), f"{label}按下时长", 0, 10000)
    action_kind = choice(data.get("action_kind", "click"), ACTION_KIND_LABELS, f"{label}动作类型")
    key_combo = normalize_key_combo(data.get("key_combo", ""), f"{label}按键组合", allow_empty=action_kind != "key")
    wheel_delta = integer(data.get("wheel_delta", -1), f"{label}滚轮步数", -50, 50)
    if wheel_delta == 0:
        wheel_delta = -1
    raw_text = data.get("text_value", "")
    if raw_text is None:
        raw_text = ""
    if not isinstance(raw_text, str):
        raise ValueError(f"{label}输入文本需要为字符串")
    raw_script = data.get("script_name", "")
    if raw_script is None:
        raw_script = ""
    if not isinstance(raw_script, str):
        raise ValueError(f"{label}脚本名称需要为字符串")

    return asdict(ClickPoint(
        enabled=boolean(data.get("enabled", True), f"{label}启用状态"),
        name=name.strip(),
        x=integer(data.get("x", 0), f"{label} X 坐标", -100000, 100000),
        y=integer(data.get("y", 0), f"{label} Y 坐标", -100000, 100000),
        button=choice(data.get("button", "Left"), BUTTON_LABELS, f"{label}鼠标按键"),
        click_type=choice(data.get("click_type", "Single"), CLICK_LABELS, f"{label}点击类型"),
        interval_ms=low, interval_min_ms=low, interval_max_ms=high,
        jitter_px=jitter, hold_ms=hold,
        action_kind=action_kind,
        key_combo=key_combo,
        wheel_delta=wheel_delta,
        text_value=raw_text,
        script_name=raw_script.strip(),
    ))


def normalize_profile(data):
    if not isinstance(data, dict):
        raise ValueError("方案需要是一个对象")
    points = data.get("points", [])
    if not isinstance(points, list):
        raise ValueError("方案的 points 需要是点位数组")
    old_modes = {"并行": "Parallel", "顺序": "Sequential", "随机": "Random"}
    mode = data.get("mode", "Sequential")
    if isinstance(mode, str):
        mode = old_modes.get(mode, mode)
    coord_mode = choice(data.get("coord_mode", "screen"), COORD_MODE_LABELS, "坐标系")
    target_title = data.get("target_title", "") or ""
    target_process = data.get("target_process", "") or ""
    if not isinstance(target_title, str) or not isinstance(target_process, str):
        raise ValueError("目标窗口信息需要为字符串")
    return {
        "mode": choice(mode, MODE_LABELS, "执行方式"),
        "countdown": integer(data.get("countdown", 3), "启动倒计时", 0, 60),
        "max_duration": integer(data.get("max_duration", 0), "最长运行时间", 0, 86400),
        "max_clicks": integer(data.get("max_clicks", 0), "最多点击次数", 0, 9999999),
        "max_rounds": integer(data.get("max_rounds", 0), "最多执行轮数", 0, 9999999),
        "corner_stop": boolean(data.get("corner_stop", True), "左上角停止"),
        "switch_hotkey": normalize_hotkey(data.get("switch_hotkey", "")),
        "coord_mode": coord_mode,
        "target_title": target_title.strip(),
        "target_process": target_process.strip(),
        "ref_width": integer(data.get("ref_width", 0), "参考窗口宽度", 0, 100000),
        "ref_height": integer(data.get("ref_height", 0), "参考窗口高度", 0, 100000),
        "points": [normalize_point(point, index) for index, point in enumerate(points, 1)],
    }
