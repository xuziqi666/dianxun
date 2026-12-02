"""Variables, environment sampling, and rule engine for automatic profile switching."""
import ctypes
from ctypes import wintypes
from dataclasses import dataclass, field
import datetime
from pathlib import Path
import re
from typing import Callable, Dict, List, Optional, Tuple

from Util.Profiles import boolean, choice, integer, number


CONDITION_KIND_LABELS = {
    "variable": "变量",
    "window_title": "前台窗口标题",
    "process_name": "前台进程名",
    "time_range": "时间段",
    "pixel_color": "屏幕像素色值",
}

OPERATOR_LABELS = {
    "eq": "等于",
    "ne": "不等于",
    "contains": "包含",
    "regex": "正则匹配",
    "gt": "大于 (>)",
    "ge": "大于等于 (>=)",
    "lt": "小于 (<)",
    "le": "小于等于 (<=)",
    "in": "在时段内",
    "not_in": "不在时段内",
}

KIND_OPERATORS = {
    "variable": ("eq", "ne", "contains", "gt", "ge", "lt", "le"),
    "window_title": ("contains", "eq", "ne", "regex"),
    "process_name": ("eq", "ne", "contains"),
    "time_range": ("in", "not_in"),
    "pixel_color": ("eq", "ne"),
}

_TIME_RANGE_RE = re.compile(r"^\s*(\d{1,2}):(\d{2})\s*[-–~]\s*(\d{1,2}):(\d{2})\s*$")
_HEX_COLOR_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")


def parse_hex_color(value: str) -> Tuple[int, int, int]:
    if not isinstance(value, str):
        raise ValueError("颜色格式需要为 #RRGGBB")
    match = _HEX_COLOR_RE.fullmatch(value.strip())
    if not match:
        raise ValueError(f"颜色格式无效：{value}（应为 #RRGGBB）")
    raw = match.group(1)
    return int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16)


def normalize_hex_color(value: str) -> str:
    r, g, b = parse_hex_color(value)
    return f"#{r:02X}{g:02X}{b:02X}"


def parse_time_range(value: str) -> Tuple[int, int]:
    if not isinstance(value, str):
        raise ValueError("时间段格式需要为 HH:MM-HH:MM")
    match = _TIME_RANGE_RE.fullmatch(value)
    if not match:
        raise ValueError(f"时间段格式无效：{value}（示例：09:00-18:00）")
    sh, sm, eh, em = (int(part) for part in match.groups())
    if not (0 <= sh <= 23 and 0 <= sm <= 59 and 0 <= eh <= 23 and 0 <= em <= 59):
        raise ValueError(f"时间段超出有效范围：{value}")
    return sh * 60 + sm, eh * 60 + em


def normalize_time_range(value: str) -> str:
    start, end = parse_time_range(value)
    return f"{start // 60:02d}:{start % 60:02d}-{end // 60:02d}:{end % 60:02d}"


def normalize_variables(data) -> Dict[str, str]:
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError("变量集合需要是一个对象")
    result: Dict[str, str] = {}
    for key, value in data.items():
        if not isinstance(key, str) or not key.strip():
            raise ValueError("变量名不能为空")
        clean_key = key.strip()
        if isinstance(value, (dict, list)):
            raise ValueError(f"变量“{clean_key}”的值不能为复杂对象")
        result[clean_key] = "" if value is None else str(value)
    return result


def normalize_condition(data, index=1) -> dict:
    if not isinstance(data, dict):
        raise ValueError(f"第 {index} 个条件需要是一个对象")
    label = f"第 {index} 个条件"
    kind = choice(data.get("kind", "variable"), CONDITION_KIND_LABELS, f"{label}类型")
    valid_ops = {op: OPERATOR_LABELS[op] for op in KIND_OPERATORS[kind]}
    default_op = KIND_OPERATORS[kind][0]
    operator = choice(data.get("operator", default_op), valid_ops, f"{label}运算符")
    key = data.get("key", "")
    if not isinstance(key, str):
        raise ValueError(f"{label}键名需要为字符串")
    key = key.strip()
    raw_value = data.get("value", "")
    if isinstance(raw_value, (dict, list)):
        raise ValueError(f"{label}值无效")
    value = "" if raw_value is None else str(raw_value).strip()
    x = integer(data.get("x", 0), f"{label} X 坐标", -100000, 100000)
    y = integer(data.get("y", 0), f"{label} Y 坐标", -100000, 100000)
    tolerance = integer(data.get("tolerance", 12), f"{label}容差", 0, 255)

    if kind == "variable":
        if not key:
            raise ValueError(f"{label}需要指定变量名")
    elif kind in ("window_title", "process_name"):
        if not value:
            raise ValueError(f"{label}需要填写匹配文本")
        if operator == "regex":
            try:
                re.compile(value)
            except re.error as exc:
                raise ValueError(f"{label}正则表达式无效：{exc}") from None
    elif kind == "time_range":
        value = normalize_time_range(value)
    elif kind == "pixel_color":
        value = normalize_hex_color(value or "#000000")

    return {
        "kind": kind,
        "operator": operator,
        "key": key,
        "value": value,
        "x": x,
        "y": y,
        "tolerance": tolerance,
    }


def normalize_rule(data, index=1) -> dict:
    if not isinstance(data, dict):
        raise ValueError(f"第 {index} 条规则需要是一个对象")
    label = f"第 {index} 条规则"
    name = data.get("name", f"规则 {index}")
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f"{label}名称不能为空")
    target_profile = data.get("target_profile", "")
    if not isinstance(target_profile, str) or not target_profile.strip():
        raise ValueError(f"{label}需要指定目标方案")
    raw_conditions = data.get("conditions", [])
    if not isinstance(raw_conditions, list) or not raw_conditions:
        raise ValueError(f"{label}至少需要一条条件")
    conditions = [normalize_condition(cond, idx) for idx, cond in enumerate(raw_conditions, 1)]
    return {
        "enabled": boolean(data.get("enabled", True), f"{label}启用状态"),
        "name": name.strip(),
        "match_all": boolean(data.get("match_all", True), f"{label}组合方式"),
        "conditions": conditions,
        "target_profile": target_profile.strip(),
        "interval_scale": number(data.get("interval_scale", 1.0), f"{label}间隔倍率", 0.1, 20.0),
        "offset_x": integer(data.get("offset_x", 0), f"{label} X 偏移", -10000, 10000),
        "offset_y": integer(data.get("offset_y", 0), f"{label} Y 偏移", -10000, 10000),
    }


def normalize_rules(data) -> List[dict]:
    if data is None:
        return []
    if not isinstance(data, list):
        raise ValueError("规则列表需要是一个数组")
    return [normalize_rule(item, idx) for idx, item in enumerate(data, 1)]


def describe_condition(cond: dict) -> str:
    kind = cond["kind"]
    op = OPERATOR_LABELS.get(cond["operator"], cond["operator"])
    if kind == "variable":
        return f"变量[{cond['key']}] {op} {cond['value']}"
    if kind == "window_title":
        return f"窗口标题 {op} “{cond['value']}”"
    if kind == "process_name":
        return f"进程名 {op} “{cond['value']}”"
    if kind == "time_range":
        return f"时间 {op} {cond['value']}"
    if kind == "pixel_color":
        return f"像素({cond['x']},{cond['y']}) {op} {cond['value']} (±{cond['tolerance']})"
    return str(cond)


def describe_rule(rule: dict) -> str:
    joiner = " 且 " if rule.get("match_all", True) else " 或 "
    summary = joiner.join(describe_condition(cond) for cond in rule.get("conditions", []))
    extras = []
    if abs(float(rule.get("interval_scale", 1.0)) - 1.0) > 1e-6:
        extras.append(f"间隔×{rule['interval_scale']:g}")
    if rule.get("offset_x") or rule.get("offset_y"):
        extras.append(f"偏移({rule['offset_x']},{rule['offset_y']})")
    tail = f"（{'，'.join(extras)}）" if extras else ""
    return f"{summary} → {rule['target_profile']}{tail}"


@dataclass
class EnvironmentSnapshot:
    variables: Dict[str, str] = field(default_factory=dict)
    window_title: str = ""
    process_name: str = ""
    now_minutes: int = 0
    pixel_reader: Optional[Callable[[int, int], Optional[Tuple[int, int, int]]]] = None


@dataclass(frozen=True)
class SceneMatch:
    rule_name: str
    target_profile: str
    interval_scale: float = 1.0
    offset_x: int = 0
    offset_y: int = 0


def sample_foreground_window() -> Tuple[str, str]:
    """Return (window_title, process_name) for the active foreground window on Windows."""
    try:
        import win32gui
        import win32process
    except ImportError:
        return "", ""
    try:
        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            return "", ""
        title = win32gui.GetWindowText(hwnd) or ""
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        process_name = ""
        if pid:
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
            if handle:
                try:
                    size = wintypes.DWORD(1024)
                    buf = ctypes.create_unicode_buffer(size.value)
                    if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                        process_name = Path(buf.value).name
                finally:
                    kernel32.CloseHandle(handle)
        return title, process_name
    except Exception:
        return "", ""


def sample_environment(variables: Dict[str, str],
                       pixel_reader: Optional[Callable[[int, int], Optional[Tuple[int, int, int]]]] = None,
                       window_sampler: Optional[Callable[[], Tuple[str, str]]] = None,
                       now: Optional[datetime.datetime] = None) -> EnvironmentSnapshot:
    title, process_name = (window_sampler or sample_foreground_window)()
    current = now or datetime.datetime.now()
    if pixel_reader is None:
        from Util.Screen import get_pixel_rgb
        pixel_reader = get_pixel_rgb
    return EnvironmentSnapshot(
        variables=dict(variables or {}),
        window_title=title or "",
        process_name=process_name or "",
        now_minutes=current.hour * 60 + current.minute,
        pixel_reader=pixel_reader,
    )


def _compare_numeric(left_text: str, right_text: str, op: str) -> bool:
    try:
        left, right = float(left_text), float(right_text)
    except (TypeError, ValueError):
        return False
    if op == "gt":
        return left > right
    if op == "ge":
        return left >= right
    if op == "lt":
        return left < right
    if op == "le":
        return left <= right
    return False


def evaluate_condition(cond: dict, snapshot: EnvironmentSnapshot) -> bool:
    kind = cond["kind"]
    op = cond["operator"]
    expected = cond["value"]

    if kind == "variable":
        actual = snapshot.variables.get(cond["key"], "")
        if op == "eq":
            return actual == expected
        if op == "ne":
            return actual != expected
        if op == "contains":
            return expected in actual
        return _compare_numeric(actual, expected, op)

    if kind == "window_title":
        actual = snapshot.window_title or ""
        if op == "contains":
            return expected.lower() in actual.lower()
        if op == "eq":
            return actual.lower() == expected.lower()
        if op == "ne":
            return actual.lower() != expected.lower()
        if op == "regex":
            try:
                return re.search(expected, actual, re.IGNORECASE) is not None
            except re.error:
                return False
        return False

    if kind == "process_name":
        actual = (snapshot.process_name or "").lower()
        target = expected.lower()
        if op == "eq":
            return actual == target or (not target.endswith(".exe") and actual == target + ".exe")
        if op == "ne":
            return not (actual == target or (not target.endswith(".exe") and actual == target + ".exe"))
        if op == "contains":
            return target in actual
        return False

    if kind == "time_range":
        try:
            start, end = parse_time_range(expected)
        except ValueError:
            return False
        now_min = snapshot.now_minutes
        if start <= end:
            matched = start <= now_min <= end
        else:
            # Overnight range such as 22:00-06:00
            matched = now_min >= start or now_min <= end
        return matched if op == "in" else not matched

    if kind == "pixel_color":
        if not snapshot.pixel_reader:
            return False
        rgb = snapshot.pixel_reader(int(cond["x"]), int(cond["y"]))
        if rgb is None or len(rgb) != 3:
            return False
        try:
            tr, tg, tb = parse_hex_color(expected)
        except ValueError:
            return False
        tol = int(cond.get("tolerance", 12))
        matched = max(abs(rgb[0] - tr), abs(rgb[1] - tg), abs(rgb[2] - tb)) <= tol
        return matched if op == "eq" else not matched

    return False


def evaluate_rule(rule: dict, snapshot: EnvironmentSnapshot) -> bool:
    if not rule.get("enabled", True):
        return False
    conditions = rule.get("conditions") or []
    if not conditions:
        return False
    matcher = all if rule.get("match_all", True) else any
    return matcher(evaluate_condition(cond, snapshot) for cond in conditions)


def resolve_scene(rules: List[dict], snapshot: EnvironmentSnapshot, available_profiles) -> Optional[SceneMatch]:
    for rule in rules:
        target = rule.get("target_profile", "")
        if target not in available_profiles:
            continue
        if evaluate_rule(rule, snapshot):
            return SceneMatch(
                rule_name=rule["name"],
                target_profile=target,
                interval_scale=float(rule.get("interval_scale", 1.0)),
                offset_x=int(rule.get("offset_x", 0)),
                offset_y=int(rule.get("offset_y", 0)),
            )
    return None
