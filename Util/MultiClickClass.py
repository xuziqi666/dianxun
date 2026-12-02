from dataclasses import dataclass, replace
from pathlib import Path
import random
import threading
import time
from typing import Callable, List, Optional

from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QCursor
from loguru import logger

from Event import ScriptEvent
from Util.Keys import format_key_combo, parse_key_combo
from Util.WindowTarget import CoordinateMapper


@dataclass
class ClickPoint:
    enabled: bool
    name: str
    x: int
    y: int
    button: str
    click_type: str
    interval_ms: int
    interval_min_ms: int = 0
    interval_max_ms: int = 0
    jitter_px: int = 0
    hold_ms: int = 0
    action_kind: str = "click"
    key_combo: str = ""
    wheel_delta: int = -1
    text_value: str = ""
    script_name: str = ""


@dataclass(frozen=True)
class ResolvedRunPlan:
    profile_name: str
    rule_name: str
    points: List[ClickPoint]
    mode: str
    interval_scale: float = 1.0
    offset_x: int = 0
    offset_y: int = 0
    coord_mapper: Optional[CoordinateMapper] = None


class ImmediateClickContext:
    """Zero-delay input events still expect an executor with sleep()."""
    @staticmethod
    def sleep(msecs):
        if msecs > 0:
            time.sleep(msecs / 1000.0)


def is_in_stop_corner(pos) -> bool:
    """Only match the primary screen's top-left corner [0..2, 0..2].

    Prevents false triggers when a secondary monitor sits at negative X/Y.
    """
    return 0 <= pos.x() <= 2 and 0 <= pos.y() <= 2


def describe_point_action(point: ClickPoint) -> str:
    kind = getattr(point, "action_kind", "click") or "click"
    if kind == "click":
        btn = {"Left": "左键", "Right": "右键", "Middle": "中键"}.get(point.button, point.button)
        click_type = "双击" if point.click_type == "Double" else "单击"
        return f"{btn} {click_type}"
    if kind == "key":
        return f"按键 {format_key_combo(point.key_combo) or '未设'}"
    if kind == "wheel":
        delta = int(getattr(point, "wheel_delta", -1) or -1)
        direction = "上滚" if delta > 0 else "下滚"
        return f"{direction} ×{abs(delta)}"
    if kind == "text":
        preview = (getattr(point, "text_value", "") or "").replace("\n", " ")
        if len(preview) > 8:
            preview = preview[:8] + "…"
        return f"文本 {preview or '空'}"
    if kind == "script":
        name = Path(getattr(point, "script_name", "") or "").stem
        if len(name) > 8:
            name = name[:8] + "…"
        return f"脚本 {name or '未选'}"
    return kind


def _resolve_target_xy(point: ClickPoint, offset_x=0, offset_y=0, coord_mapper: Optional[CoordinateMapper] = None):
    if coord_mapper is not None and coord_mapper.requires_window:
        mapped = coord_mapper.to_screen(point.x, point.y)
        if mapped is None:
            label = coord_mapper.title or coord_mapper.process or "目标窗口"
            raise RuntimeError(f"未找到目标窗口：{label}")
        base_x, base_y = mapped
    else:
        base_x, base_y = int(point.x), int(point.y)
    jitter = max(0, int(getattr(point, "jitter_px", 0) or 0))
    dx = random.randint(-jitter, jitter) if jitter > 0 else 0
    dy = random.randint(-jitter, jitter) if jitter > 0 else 0
    return base_x + int(offset_x) + dx, base_y + int(offset_y) + dy


def _execute_script_point(script_path: Path, context, can_continue=None):
    from Util.RunScriptClass import ExecutionStopped, RunScriptMeta

    if not script_path.is_file():
        raise FileNotFoundError(f"找不到脚本文件：{script_path.name}")

    class _InlineRunner(RunScriptMeta):
        def __init__(self):
            self._init_execution()
            self.runtimes = 1

        def is_stopping(self):
            return self._stop_requested or bool(can_continue and not can_continue())

        def sleep(self, msecs):
            if self.is_stopping():
                raise ExecutionStopped()
            context.sleep(msecs)
            if self.is_stopping():
                raise ExecutionStopped()

        def _log(self, text):
            pass

        def _status(self, text):
            pass

    runner = _InlineRunner()
    try:
        runner.run_script_from_path(script_path, runtimes=1)
        return True
    except ExecutionStopped:
        return False
    finally:
        runner._release_inputs()


def execute_click(point, context=None, can_continue=None, offset_x=0, offset_y=0,
                  coord_mapper: Optional[CoordinateMapper] = None, scripts_dir: Optional[Path] = None):
    """Execute any configured ClickPoint action (click, key, wheel, text, script)."""
    context = context or ImmediateClickContext()
    kind = getattr(point, "action_kind", "click") or "click"
    hold = max(0, int(getattr(point, "hold_ms", 0) or 0))

    if kind == "click":
        count = 2 if point.click_type == "Double" else 1
        target_x, target_y = _resolve_target_xy(point, offset_x, offset_y, coord_mapper)
        for index in range(count):
            if can_continue and not can_continue():
                return False
            try:
                ScriptEvent({
                    "delay": 0, "event_type": "EM",
                    "action_type": f"mouse {point.button.lower()} down",
                    "action": [target_x, target_y],
                }).execute(context)
                if hold > 0:
                    context.sleep(hold)
            finally:
                # Always release the button, including when execution fails/stops.
                ScriptEvent({
                    "delay": 0, "event_type": "EM",
                    "action_type": f"mouse {point.button.lower()} up",
                    "action": [-1, -1],
                }).execute(ImmediateClickContext())
            if index + 1 < count:
                context.sleep(40)
        return True

    if kind == "key":
        if can_continue and not can_continue():
            return False
        keys = parse_key_combo(getattr(point, "key_combo", ""))
        pressed = []
        try:
            for vk, name, ext in keys:
                if can_continue and not can_continue():
                    return False
                ScriptEvent({
                    "delay": 0, "event_type": "EK",
                    "action_type": "key down",
                    "action": [vk, name, ext],
                }).execute(context)
                pressed.append((vk, name, ext))
            if hold > 0:
                context.sleep(hold)
        finally:
            for vk, name, ext in reversed(pressed):
                ScriptEvent({
                    "delay": 0, "event_type": "EK",
                    "action_type": "key up",
                    "action": [vk, name, ext],
                }).execute(ImmediateClickContext())
        return True

    if kind == "wheel":
        delta = int(getattr(point, "wheel_delta", -1) or -1)
        steps = max(1, abs(delta))
        action_type = "mouse wheel up" if delta > 0 else "mouse wheel down"
        target_x, target_y = _resolve_target_xy(point, offset_x, offset_y, coord_mapper)
        for step in range(steps):
            if can_continue and not can_continue():
                return False
            pos = [target_x, target_y] if step == 0 else [-1, -1]
            ScriptEvent({
                "delay": 0, "event_type": "EM",
                "action_type": action_type,
                "action": pos,
            }).execute(context)
            if step + 1 < steps:
                context.sleep(20)
        return True

    if kind == "text":
        if can_continue and not can_continue():
            return False
        text = str(getattr(point, "text_value", "") or "")
        if not text:
            return True
        ScriptEvent({
            "delay": 0, "event_type": "EX",
            "action_type": "input",
            "action": text,
        }).execute(context)
        return True

    if kind == "script":
        if can_continue and not can_continue():
            return False
        raw_name = (getattr(point, "script_name", "") or "").strip()
        if not raw_name:
            raise ValueError("未指定要运行的脚本文件")
        path = Path(raw_name)
        if not path.is_absolute():
            base = Path(scripts_dir) if scripts_dir else Path.cwd() / "scripts"
            path = base / path
        return _execute_script_point(path, context, can_continue)

    raise ValueError(f"不支持的点位动作类型：{kind}")


class MultiClickClass(QThread):
    statusSignal = Signal(bool)
    tnumrdSignal = Signal(str)
    logSignal = Signal(str)
    playtuneSignal = Signal(str)
    countdownSignal = Signal(int)
    statsSignal = Signal(int, int, str)
    profileSwitchedSignal = Signal(str, str)
    activePointSignal = Signal(int)

    def __init__(self, frame, points: List[ClickPoint], mode="Parallel",
                 countdown_seconds=3, max_duration_seconds=0,
                 max_clicks=0, corner_stop=True, max_rounds=0,
                 active_profile_name="",
                 profile_resolver: Optional[Callable[[], Optional[ResolvedRunPlan]]] = None,
                 pause_when_unmatched: bool = False,
                 rule_poll_interval: float = 0.2,
                 interval_scale: float = 1.0,
                 offset_x: int = 0, offset_y: int = 0,
                 coord_mapper: Optional[CoordinateMapper] = None,
                 scripts_dir: Optional[Path] = None):
        super().__init__(frame)
        self._set_point_list(points)
        self.mode = mode
        self.active_profile_name = active_profile_name
        self.active_rule_name = ""
        self.profile_resolver = profile_resolver
        self.pause_when_unmatched = bool(pause_when_unmatched)
        self.rule_poll_interval = max(0.02, float(rule_poll_interval))
        self.interval_scale = max(0.1, float(interval_scale))
        self.offset_x = int(offset_x)
        self.offset_y = int(offset_y)
        self.coord_mapper = coord_mapper
        self.scripts_dir = Path(scripts_dir) if scripts_dir else None
        self.countdown_seconds = max(0, int(countdown_seconds))
        self.max_duration_seconds = max(0, int(max_duration_seconds))
        self.max_clicks = max(0, int(max_clicks))
        self.max_rounds = max(0, int(max_rounds))
        self.corner_stop = corner_stop
        self.stop_flag = False
        self.pause_flag = False
        self.rule_waiting = False
        self.window_waiting = False
        self._plan_changed = False
        self._last_rule_check = 0.0
        self._wake = threading.Event()
        self._clock_lock = threading.Lock()
        self.paused_total = 0.0
        self.pause_started = None
        self.started_at = None
        self.finished_at = None
        self.click_count = 0
        self.outcome = "stopped"
        self.message = "已停止"
        self.error_message = ""
        self.logSignal.connect(frame.append_log)
        self.tnumrdSignal.connect(frame.set_status)
        self.playtuneSignal.connect(frame.playtune)
        self.countdownSignal.connect(frame.show_multiclick_countdown)
        self.statsSignal.connect(frame.update_multiclick_runtime)
        if hasattr(frame, "on_multiclick_profile_switched"):
            self.profileSwitchedSignal.connect(frame.on_multiclick_profile_switched)
        if hasattr(frame, "on_multiclick_active_point"):
            self.activePointSignal.connect(frame.on_multiclick_active_point)

    def _set_point_list(self, all_points: List[ClickPoint]):
        self.points = []
        self._source_rows = []
        for row_index, point in enumerate(all_points):
            if point.enabled:
                self.points.append(replace(point))
                self._source_rows.append(row_index)

    def stop(self):
        self.stop_flag = True
        self._wake.set()

    def _update_clock_pause_locked(self):
        paused_now = self.pause_flag or self.rule_waiting or self.window_waiting
        now = time.monotonic()
        if paused_now and self.pause_started is None and self.started_at is not None:
            self.pause_started = now
        elif not paused_now and self.pause_started is not None:
            self.paused_total += now - self.pause_started
            self.pause_started = None

    def set_pause(self, paused=True):
        with self._clock_lock:
            if paused == self.pause_flag:
                return
            self.pause_flag = paused
            self._update_clock_pause_locked()
        self._wake.set()

    def _set_rule_waiting(self, waiting: bool):
        changed = False
        with self._clock_lock:
            if waiting != self.rule_waiting:
                self.rule_waiting = waiting
                self._update_clock_pause_locked()
                changed = True
        if changed:
            if waiting:
                self.tnumrdSignal.emit("等待规则匹配…")
                self.logSignal.emit("未命中切换规则，自动暂停等待")
            else:
                self.tnumrdSignal.emit("正在运行")
                self.logSignal.emit("已命中切换规则，恢复运行")
            self._wake.set()

    def _set_window_waiting(self, waiting: bool):
        changed = False
        with self._clock_lock:
            if waiting != self.window_waiting:
                self.window_waiting = waiting
                self._update_clock_pause_locked()
                changed = True
        if changed:
            if waiting:
                label = (self.coord_mapper.title or self.coord_mapper.process or "目标窗口") if self.coord_mapper else "目标窗口"
                self.tnumrdSignal.emit("等待目标窗口…")
                self.logSignal.emit(f"未找到绑定窗口「{label}」，暂停等待窗口出现")
            else:
                self.tnumrdSignal.emit("正在运行")
                self.logSignal.emit("已定位目标窗口，恢复运行")
            self._wake.set()

    def toggle_pause(self):
        self.set_pause(not self.pause_flag)
        self.logSignal.emit("任务已暂停" if self.pause_flag else "任务已继续")

    def active_elapsed(self):
        with self._clock_lock:
            if self.started_at is None:
                return 0.0
            end = self.pause_started if self.pause_started is not None else (self.finished_at or time.monotonic())
            return max(0.0, end - self.started_at - self.paused_total)

    def _finish_by_limit(self, message):
        if not self.stop_flag:
            self.outcome = "completed"
            self.message = message
            self.logSignal.emit(message)
        self.stop_flag = True
        return True

    def should_stop_by_limit(self, start_time=None, click_count=None):
        if self.stop_flag:
            return True
        count = self.click_count if click_count is None else click_count
        if self.max_clicks and count >= self.max_clicks:
            return self._finish_by_limit(f"已完成 {count} 次点击")
        if self.max_rounds and self.points and count >= self.max_rounds * len(self.points):
            return self._finish_by_limit(f"已完成 {self.max_rounds} 轮")
        if self.max_duration_seconds and self.active_elapsed() >= self.max_duration_seconds:
            return self._finish_by_limit("已达到最长运行时间")
        if self.corner_stop:
            pos = QCursor.pos()
            if is_in_stop_corner(pos):
                self.message = "鼠标移到左上角，已停止"
                self.logSignal.emit(self.message)
                self.stop()
                return True
        return False

    def _poll_rules(self, force=False):
        if self.profile_resolver is None or self.stop_flag:
            return
        now = time.monotonic()
        if not force and (now - self._last_rule_check) < self.rule_poll_interval:
            return
        self._last_rule_check = now
        try:
            plan = self.profile_resolver()
        except Exception as exc:
            logger.exception("Rule evaluation failed")
            self.logSignal.emit(f"规则检测异常：{exc}")
            return

        if plan is None:
            if self.pause_when_unmatched:
                self._set_rule_waiting(True)
            return

        enabled_points = [replace(point) for point in plan.points if point.enabled]
        if not enabled_points:
            if self.pause_when_unmatched:
                self._set_rule_waiting(True)
            return

        if self.rule_waiting:
            self._set_rule_waiting(False)

        old_sig = self.coord_mapper.signature() if self.coord_mapper else None
        new_sig = plan.coord_mapper.signature() if plan.coord_mapper else None
        changed = (
            plan.profile_name != self.active_profile_name
            or plan.rule_name != self.active_rule_name
            or plan.mode != self.mode
            or abs(float(plan.interval_scale) - self.interval_scale) > 1e-6
            or int(plan.offset_x) != self.offset_x
            or int(plan.offset_y) != self.offset_y
            or old_sig != new_sig
            or enabled_points != self.points
        )
        if changed:
            previous = self.active_profile_name
            self._set_point_list(plan.points)
            self.mode = plan.mode
            self.active_profile_name = plan.profile_name
            self.active_rule_name = plan.rule_name
            self.interval_scale = max(0.1, float(plan.interval_scale))
            self.offset_x = int(plan.offset_x)
            self.offset_y = int(plan.offset_y)
            self.coord_mapper = plan.coord_mapper
            self._plan_changed = True
            if previous != plan.profile_name or plan.rule_name:
                self.logSignal.emit(f"规则「{plan.rule_name}」切换至方案「{plan.profile_name}」")
                self.profileSwitchedSignal.emit(plan.profile_name, plan.rule_name)

    def _needs_window(self):
        if not self.coord_mapper or not self.coord_mapper.requires_window:
            return False
        return any((getattr(p, "action_kind", "click") or "click") in ("click", "wheel") for p in self.points)

    def _checkpoint(self):
        while not self.should_stop_by_limit():
            if self.started_at is not None:
                self._poll_rules()
                if not self.rule_waiting and self._needs_window():
                    self._set_window_waiting(not self.coord_mapper.available())
                elif self.window_waiting:
                    self._set_window_waiting(False)
            if not self.pause_flag and not self.rule_waiting and not self.window_waiting:
                return True
            self._wake.wait(0.02)
            self._wake.clear()
        return False

    def sleep(self, msecs, abort_on_plan_change=False):
        remaining = max(0.0, float(msecs)) / 1000.0
        while remaining > 0 and self._checkpoint():
            if abort_on_plan_change and self._plan_changed:
                return
            started = time.monotonic()
            self._wake.wait(min(0.01, remaining))
            self._wake.clear()
            if not self.pause_flag and not self.rule_waiting and not self.window_waiting:
                remaining -= time.monotonic() - started

    @staticmethod
    def next_interval(point, scale=1.0):
        low = max(1, point.interval_min_ms or point.interval_ms)
        high = max(low, point.interval_max_ms or point.interval_ms)
        base = random.randint(low, high)
        return max(1, int(round(base * max(0.1, float(scale)))))

    def click_point(self, point):
        return execute_click(
            point, self, self._checkpoint,
            offset_x=self.offset_x, offset_y=self.offset_y,
            coord_mapper=self.coord_mapper,
            scripts_dir=self.scripts_dir,
        )

    def _perform_point(self, point, list_index=0):
        if not self._checkpoint():
            return False
        source_row = self._source_rows[list_index] if 0 <= list_index < len(self._source_rows) else -1
        self.activePointSignal.emit(source_row)
        if not self.click_point(point):
            return False
        self.click_count += 1
        self.emit_stats(point)
        self.should_stop_by_limit()
        return not self.stop_flag

    def emit_stats(self, point):
        action_text = describe_point_action(point)
        prefix = f"[{self.active_profile_name}] " if self.profile_resolver and self.active_profile_name else ""
        self.statsSignal.emit(self.click_count, int(self.active_elapsed()),
                              f"{prefix}{point.name} · {action_text}")

    def run(self):
        success = False
        try:
            if not self.points and self.profile_resolver is None:
                raise ValueError("没有启用的点位")
            for left in range(self.countdown_seconds, 0, -1):
                if not self._checkpoint():
                    return
                self.countdownSignal.emit(left)
                self.sleep(1000)
            if not self._checkpoint():
                return
            with self._clock_lock:
                self.started_at = time.monotonic()
                self.paused_total = 0.0
                self.pause_started = None
            self.playtuneSignal.emit("start.wav")
            self.tnumrdSignal.emit("正在运行")
            self.logSignal.emit("多点连点已启动")
            self._poll_rules(force=True)
            if not self.points and not self.rule_waiting:
                raise ValueError("没有启用的点位")
            next_run = [0.0] * len(self.points)
            index = 0
            self._plan_changed = False
            while self._checkpoint():
                if self._plan_changed:
                    next_run = [0.0] * len(self.points)
                    index = 0
                    self._plan_changed = False
                if not self.points:
                    self.sleep(20)
                    continue
                if self.mode == "Parallel":
                    now = self.active_elapsed()
                    due = [i for i, deadline in enumerate(next_run) if now >= deadline]
                    if not due:
                        self.sleep(min(10, max(1, (min(next_run) - now) * 1000)), abort_on_plan_change=True)
                        continue
                    for i in due:
                        if self._plan_changed or i >= len(self.points):
                            break
                        point = self.points[i]
                        if not self._perform_point(point, i):
                            break
                        if not self._plan_changed and i < len(next_run):
                            next_run[i] = self.active_elapsed() + self.next_interval(point, self.interval_scale) / 1000
                else:
                    if index >= len(self.points):
                        index = 0
                    chosen_idx = random.randrange(len(self.points)) if self.mode == "Random" else index
                    point = self.points[chosen_idx]
                    if not self._perform_point(point, chosen_idx):
                        break
                    if self._plan_changed:
                        continue
                    index = (index + 1) % max(1, len(self.points))
                    self.sleep(self.next_interval(point, self.interval_scale), abort_on_plan_change=True)
            success = self.outcome == "completed"
        except Exception as exc:
            self.outcome = "failed"
            self.error_message = str(exc)
            self.message = f"多点连点失败：{exc}"
            logger.exception("Multi-click failed")
            self.logSignal.emit(self.message)
        finally:
            self.finished_at = time.monotonic()
            self.activePointSignal.emit(-1)
            self.logSignal.emit(self.message)
            self.tnumrdSignal.emit(self.message)
            self.playtuneSignal.emit("end.wav")
            self.statusSignal.emit(success)
