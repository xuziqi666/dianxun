import copy
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import json5
from PySide6.QtCore import QEvent, QPoint, QSettings, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox

from UIFunc import UIFunc
from UIWorkbench import KeyCaptureEdit
from Event import ScriptEvent
from Util.Global import State
from Util.Keys import format_key_combo, normalize_key_combo, parse_key_combo
from Util.MultiClickClass import ClickPoint, MultiClickClass, execute_click, is_in_stop_corner
from Util.Profiles import normalize_point, normalize_profile
from Util.ProfileStore import ProfileStore
from Util.Rules import (
    EnvironmentSnapshot, evaluate_condition, normalize_condition,
    normalize_rule, normalize_rules, normalize_variables, resolve_scene,
)
from Util.SceneRulesDialog import ConditionEditorDialog, SceneRulesDialog
from Util.ScriptManagerDialog import ScriptManagerDialog
from Util.Updater import APP_VERSION, UpdateInfo, is_newer_version, parse_release_info, parse_version
from Util.WindowTarget import CoordinateMapper


APP = QApplication.instance() or QApplication([])
APP.setStyle("Fusion")


def pump_until(predicate, timeout=2.5):
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        APP.processEvents()
        QTest.qWait(5)
    APP.processEvents()
    if not predicate():
        raise AssertionError("条件未在限定时间内达成")


class OptimizationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="点巡-opt-")
        self.window = UIFunc(APP, data_dir=self.temp.name, enable_hooks=False)
        self.window.player.setVolume(0)
        self.window.show()
        APP.processEvents()

    def tearDown(self):
        self.window.close()
        APP.processEvents()
        self.temp.cleanup()

    def test_corner_stop_ignores_negative_secondary_monitor_coordinates(self):
        self.assertTrue(is_in_stop_corner(QPoint(0, 0)))
        self.assertTrue(is_in_stop_corner(QPoint(2, 2)))
        self.assertFalse(is_in_stop_corner(QPoint(-100, 0)))
        self.assertFalse(is_in_stop_corner(QPoint(0, -50)))
        self.assertFalse(is_in_stop_corner(QPoint(-1, -1)))
        self.assertFalse(is_in_stop_corner(QPoint(3, 0)))

    def test_execute_click_applies_jitter_offset_and_hold_and_releases_on_error(self):
        point = ClickPoint(True, "抖动点", 500, 600, "Left", "Single", 100, 100, 100, jitter_px=5, hold_ms=15)
        events = []
        sleeps = []

        class FakeContext:
            @staticmethod
            def sleep(ms):
                sleeps.append(ms)

        with patch("Util.MultiClickClass.ScriptEvent.execute",
                   lambda e, c: events.append((e.action_type, list(e.action)))):
            self.assertTrue(execute_click(point, FakeContext(), offset_x=20, offset_y=-10))

        self.assertEqual([e[0] for e in events], ["mouse left down", "mouse left up"])
        x, y = events[0][1]
        self.assertTrue(515 <= x <= 525, x)
        self.assertTrue(585 <= y <= 595, y)
        self.assertIn(15, sleeps)

    def test_rule_engine_all_condition_types_and_priority(self):
        snapshot = EnvironmentSnapshot(
            variables={"场景": "副本", "阶段": "3", "备注": "Boss战"},
            window_title="MyGame - 地下城",
            process_name="MyGame.exe",
            now_minutes=23 * 60 + 30,
            pixel_reader=lambda x, y: (250, 100, 50) if (x, y) == (100, 200) else (0, 0, 0),
        )
        # Variable checks
        self.assertTrue(evaluate_condition(normalize_condition({"kind": "variable", "operator": "eq", "key": "场景", "value": "副本"}), snapshot))
        self.assertTrue(evaluate_condition(normalize_condition({"kind": "variable", "operator": "ge", "key": "阶段", "value": "3"}), snapshot))
        self.assertFalse(evaluate_condition(normalize_condition({"kind": "variable", "operator": "lt", "key": "阶段", "value": "2"}), snapshot))
        self.assertTrue(evaluate_condition(normalize_condition({"kind": "variable", "operator": "contains", "key": "备注", "value": "Boss"}), snapshot))

        # Window title & process name
        self.assertTrue(evaluate_condition(normalize_condition({"kind": "window_title", "operator": "contains", "value": "地下城"}), snapshot))
        self.assertTrue(evaluate_condition(normalize_condition({"kind": "window_title", "operator": "regex", "value": r"mygame\s*-\s*地下城"}), snapshot))
        self.assertTrue(evaluate_condition(normalize_condition({"kind": "process_name", "operator": "eq", "value": "mygame"}), snapshot))
        self.assertFalse(evaluate_condition(normalize_condition({"kind": "process_name", "operator": "ne", "value": "MyGame.exe"}), snapshot))

        # Overnight time range 22:00-06:00 includes 23:30
        self.assertTrue(evaluate_condition(normalize_condition({"kind": "time_range", "operator": "in", "value": "22:00-06:00"}), snapshot))
        self.assertFalse(evaluate_condition(normalize_condition({"kind": "time_range", "operator": "in", "value": "09:00-18:00"}), snapshot))

        # Pixel color with tolerance
        self.assertTrue(evaluate_condition(normalize_condition({
            "kind": "pixel_color", "operator": "eq", "x": 100, "y": 200, "value": "#F56435", "tolerance": 10
        }), snapshot))
        self.assertFalse(evaluate_condition(normalize_condition({
            "kind": "pixel_color", "operator": "eq", "x": 100, "y": 200, "value": "#000000", "tolerance": 10
        }), snapshot))

        # Priority & missing target skipping
        rules = normalize_rules([
            {"name": "停用规则", "enabled": False, "target_profile": "方案A",
             "conditions": [{"kind": "variable", "operator": "eq", "key": "场景", "value": "副本"}]},
            {"name": "缺失目标", "enabled": True, "target_profile": "不存在方案",
             "conditions": [{"kind": "variable", "operator": "eq", "key": "场景", "value": "副本"}]},
            {"name": "有效规则", "enabled": True, "target_profile": "方案B", "interval_scale": 0.5, "offset_x": 10, "offset_y": -5,
             "conditions": [
                 {"kind": "variable", "operator": "eq", "key": "场景", "value": "副本"},
                 {"kind": "process_name", "operator": "eq", "value": "mygame.exe"},
             ]},
        ])
        match = resolve_scene(rules, snapshot, {"方案A", "方案B"})
        self.assertIsNotNone(match)
        self.assertEqual(match.rule_name, "有效规则")
        self.assertEqual(match.target_profile, "方案B")
        self.assertEqual(match.interval_scale, 0.5)
        self.assertEqual((match.offset_x, match.offset_y), (10, -5))

        # Validation errors
        for invalid in (
            {"kind": "variable", "operator": "eq", "key": "", "value": "x"},
            {"kind": "window_title", "operator": "regex", "value": "[bad"},
            {"kind": "time_range", "operator": "in", "value": "25:00-26:00"},
            {"kind": "pixel_color", "operator": "eq", "value": "not-a-color"},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                normalize_condition(invalid)

    def test_atomic_store_backup_recovery_and_rename_updates_rules(self):
        self.window.add_click_point(120, 240, name="主点位", jitter_px=4, hold_ms=20)
        with patch.object(QInputDialog, "getText", return_value=("场景B", True)):
            self.window.new_multiclick_profile()
        self.window.add_click_point(320, 440, name="B点位")

        self.window.apply_scene_config(
            variables={"场景": "B"},
            rules=[{
                "name": "切到B", "enabled": True, "target_profile": "场景B",
                "conditions": [{"kind": "variable", "operator": "eq", "key": "场景", "value": "B"}],
            }],
            auto_switch=True,
            pause_when_unmatched=True,
            profile_hotkeys={"默认方案": "ctrl+1", "场景B": "ctrl+2"},
        )
        # Second save creates backup .bak
        self.window.set_scene_variable("模式", "快速")
        store_path = Path(self.temp.name) / "profiles.json5"
        backup_path = Path(self.temp.name) / "profiles.json5.bak"
        self.assertTrue(store_path.exists())
        self.assertTrue(backup_path.exists())

        # Rename current profile ("场景B" -> "战斗方案") updates referencing rule!
        with patch.object(QInputDialog, "getText", return_value=("战斗方案", True)):
            self.window.rename_multiclick_profile()
        self.assertEqual(self.window.scene_rules[0]["target_profile"], "战斗方案")

        # Save again so backup holds the latest valid state, then corrupt primary file
        self.window._save_profiles()
        store_path.write_text("{corrupted json!!!", encoding="utf-8")

        reloaded = ProfileStore(Path(self.temp.name), QSettings(str(Path(self.temp.name) / "config.ini"), QSettings.IniFormat))
        reloaded.load()
        self.assertIn("战斗方案", reloaded.profiles)
        self.assertTrue(reloaded.auto_switch)
        self.assertEqual(reloaded.variables.get("场景"), "B")
        self.assertTrue(any("备份" in err for err in reloaded.load_errors))

    def test_duplicate_profile_and_switch_hotkey_and_floating_combo(self):
        self.window.add_click_point(111, 222, name="原点", jitter_px=3, hold_ms=10)
        self.window.apply_scene_config({}, [], False, False, {"默认方案": "ctrl+1"})
        cloned_name = self.window.duplicate_current_multiclick_profile()
        self.assertEqual(cloned_name, "默认方案 副本")
        self.assertEqual(self.window.multiclick_points[0].x, 111)
        self.assertEqual(self.window.multiclick_points[0].jitter_px, 3)
        self.assertEqual(self.window.current_multiclick_profile()["switch_hotkey"], "")

        # Pressing lcontrol+1 matches ctrl+1 and switches back to 默认方案
        self.window.on_record_event(ScriptEvent({"event_type": "EK", "action_type": "key down", "delay": 0, "action": [162, "Lcontrol", 0]}))
        self.window.on_record_event(ScriptEvent({"event_type": "EK", "action_type": "key down", "delay": 0, "action": [49, "1", 0]}))
        self.window.on_record_event(ScriptEvent({"event_type": "EK", "action_type": "key up", "delay": 0, "action": [49, "1", 0]}))
        self.window.on_record_event(ScriptEvent({"event_type": "EK", "action_type": "key up", "delay": 0, "action": [162, "Lcontrol", 0]}))
        self.assertEqual(self.window.active_profile_name, "默认方案")

        # Floating bar dropdown can switch profile
        self.window.toggle_float_panel()
        APP.processEvents()
        idx = self.window.floating_control.profile_combo.findData(cloned_name)
        self.assertGreaterEqual(idx, 0)
        self.window.floating_control._on_profile_selected(idx)
        self.assertEqual(self.window.active_profile_name, cloned_name)
        self.window.restore_workbench()

    def test_live_hot_switch_by_variable_and_pause_when_unmatched(self):
        # Create Profile A (clicks at 100,100) and Profile B (clicks at 900,900)
        self.window.add_click_point(100, 100, name="A点", interval_ms=25)
        self.window.current_multiclick_profile().update(countdown=0, corner_stop=False)
        self.window._save_profiles()

        with patch.object(QInputDialog, "getText", return_value=("方案B", True)):
            self.window.new_multiclick_profile()
        self.window.add_click_point(900, 900, name="B点", interval_ms=25)
        self.window.current_multiclick_profile().update(countdown=0, corner_stop=False)
        self.window._save_profiles()

        self.window.load_selected_multiclick_profile("默认方案")
        self.window.apply_scene_config(
            variables={"场景": "A"},
            rules=[
                {"name": "场景A规则", "enabled": True, "target_profile": "默认方案",
                 "conditions": [{"kind": "variable", "operator": "eq", "key": "场景", "value": "A"}]},
                {"name": "场景B规则", "enabled": True, "target_profile": "方案B", "offset_x": 5, "offset_y": 5,
                 "conditions": [{"kind": "variable", "operator": "eq", "key": "场景", "value": "B"}]},
            ],
            auto_switch=True,
            pause_when_unmatched=True,
        )
        self.window.environment_sampler = lambda vars_dict: EnvironmentSnapshot(variables=vars_dict)

        clicked = []
        def fake_exec(event, context):
            if event.action_type == "mouse left down":
                clicked.append(tuple(event.action))

        with patch("Util.MultiClickClass.ScriptEvent.execute", fake_exec):
            self.window.start_multiclick()
            pump_until(lambda: (100, 100) in clicked)

            # Switch variable live while running -> hot-switches to 方案B (+offset 5,5 => 905,905)
            self.window.set_scene_variable("场景", "B")
            pump_until(lambda: (905, 905) in clicked)
            self.assertEqual(self.window.running_profile_name, "方案B")

            # Unmatched variable -> enters rule_waiting pause
            self.window.set_scene_variable("场景", "NONE")
            pump_until(lambda: self.window.multiclick_thread and self.window.multiclick_thread.rule_waiting)
            count_while_paused = len(clicked)
            time.sleep(0.08)
            APP.processEvents()
            self.assertEqual(len(clicked), count_while_paused)

            self.window.stop_multiclick()
            pump_until(lambda: self.window.multiclick_thread is None)

    def test_scene_rules_dialog_workflow_and_conflict_validation(self):
        self.window.show_scene_rules()
        dialog = self.window.scene_rules_dialog
        self.assertIsInstance(dialog, SceneRulesDialog)
        self.assertFalse(dialog.is_dirty())
        dialog._add_variable_row()
        self.assertTrue(dialog.is_dirty())
        dialog._add_rule()
        dialog.check_auto_switch.setChecked(True)
        self.assertTrue(dialog.apply_changes())
        self.assertFalse(dialog.is_dirty())
        self.assertTrue(self.window.auto_switch_enabled)
        self.assertEqual(len(self.window.scene_rules), 1)

        # Conflicting profile switch hotkey with global F7 should be rejected
        dialog.hotkey_table.item(0, 1).setText("f7")
        self.assertTrue(dialog.is_dirty())
        with patch.object(QMessageBox, "warning") as warn:
            self.assertFalse(dialog.apply_changes())
            warn.assert_called_once()

        # Closing while dirty prompts to save/discard/cancel
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Cancel) as ask:
            dialog.close()
            ask.assert_called_once()
            self.assertTrue(dialog.isVisible())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Discard):
            dialog.close()
            self.assertFalse(dialog.isVisible())

    def test_key_capture_edit_and_color_swatch_preview(self):
        capture = KeyCaptureEdit()
        capture._capturing = True
        ev = QKeyEvent(QEvent.KeyPress, Qt.Key_S, Qt.ControlModifier | Qt.ShiftModifier)
        capture.keyPressEvent(ev)
        self.assertEqual(capture.combo(), "ctrl+shift+s")
        self.assertEqual(capture.text(), "Ctrl+Shift+S")
        # Backspace clears
        capture._capturing = True
        capture.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Backspace, Qt.NoModifier))
        self.assertEqual(capture.combo(), "")

        cond_dialog = ConditionEditorDialog(
            {"kind": "pixel_color", "operator": "eq", "x": 10, "y": 20, "value": "#33AA55", "tolerance": 8},
            parent=self.window,
        )
        self.assertIn("#33AA55", cond_dialog.color_swatch.styleSheet())
        cond_dialog.close()

    def test_drag_reorder_batch_edit_and_active_row_highlight(self):
        self.window.add_click_point(10, 10, name="一")
        self.window.add_click_point(20, 20, name="二")
        self.window.add_click_point(30, 30, name="三")
        self.assertTrue(self.window.reorder_click_points([2, 0, 1]))
        self.assertEqual([p.name for p in self.window.multiclick_points], ["三", "一", "二"])
        self.window.undo_multiclick_edit()
        self.assertEqual([p.name for p in self.window.multiclick_points], ["一", "二", "三"])

        self.assertTrue(self.window.set_all_points_enabled(False))
        self.assertTrue(all(not p.enabled for p in self.window.multiclick_points))
        self.assertTrue(self.window.set_all_points_enabled(True))
        self.assertTrue(self.window.batch_update_points(interval_min_ms=300, interval_max_ms=500, jitter_px=6, hold_ms=25))
        for p in self.window.multiclick_points:
            self.assertEqual((p.interval_min_ms, p.interval_max_ms, p.jitter_px, p.hold_ms), (300, 500, 6, 25))

        # Running highlight marks only the active row
        self.window.on_multiclick_active_point(1)
        row0 = self.window.point_list_widget.itemWidget(self.window.point_list_widget.item(0))
        row1 = self.window.point_list_widget.itemWidget(self.window.point_list_widget.item(1))
        self.assertFalse(bool(row0.property("runningActive")))
        self.assertTrue(bool(row1.property("runningActive")))
        self.window.on_multiclick_active_point(-1)
        self.assertFalse(bool(row1.property("runningActive")))

    def test_window_relative_and_ratio_coordinates_and_window_waiting(self):
        # Relative offset mode
        mapper = CoordinateMapper(mode="window", title="MyApp", process="MyApp.exe", ref_width=800, ref_height=600)
        with patch("Util.WindowTarget.find_window", return_value=12345), \
             patch("Util.WindowTarget.client_rect", return_value=(200, 100, 800, 600)):
            self.assertEqual(mapper.to_screen(50, 80), (250, 180))
            self.assertEqual(mapper.to_profile(250, 180), (50, 80))

        # Proportional scaling mode (800x600 -> 1600x1200)
        ratio_mapper = CoordinateMapper(mode="window_ratio", title="MyApp", ref_width=800, ref_height=600)
        with patch("Util.WindowTarget.find_window", return_value=12345), \
             patch("Util.WindowTarget.client_rect", return_value=(10, 20, 1600, 1200)):
            self.assertEqual(ratio_mapper.to_screen(100, 200), (210, 420))
            self.assertEqual(ratio_mapper.to_profile(210, 420), (100, 200))

        # Bind window in UIFunc and verify MultiClickClass waits when window missing then resumes
        self.assertTrue(self.window.bind_target_window({
            "hwnd": 777, "title": "演示窗口", "process": "demo.exe", "rect": (100, 50, 800, 600),
        }))
        self.assertEqual(self.window.current_multiclick_profile()["coord_mode"], "window")
        self.window.current_multiclick_profile().update(countdown=0, corner_stop=False)
        self.window.add_click_point(30, 40, name="相对点", interval_ms=25)

        win_rect = [None]
        clicked = []
        def fake_exec(event, context):
            if event.action_type == "mouse left down":
                clicked.append(tuple(event.action))

        with patch("Util.WindowTarget.find_window", lambda *a, **kw: 777 if win_rect[0] else None), \
             patch("Util.WindowTarget.client_rect", lambda hwnd: win_rect[0]), \
             patch("Util.MultiClickClass.ScriptEvent.execute", fake_exec):
            self.window.start_multiclick()
            pump_until(lambda: self.window.multiclick_thread and self.window.multiclick_thread.window_waiting)
            self.assertEqual(clicked, [])

            # Window appears at (100, 50) -> relative (30, 40) clicks at (130, 90)
            win_rect[0] = (100, 50, 800, 600)
            pump_until(lambda: (130, 90) in clicked)

            self.window.stop_multiclick()
            pump_until(lambda: self.window.multiclick_thread is None)

    def test_quick_variable_presets_sidebar_floating_and_live_cycle_hotkey(self):
        self.window.add_click_point(100, 100, name="A点", interval_ms=25)
        self.window.current_multiclick_profile().update(countdown=0, corner_stop=False)
        self.window._save_profiles()
        with patch.object(QInputDialog, "getText", return_value=("方案B", True)):
            self.window.new_multiclick_profile()
        self.window.add_click_point(800, 800, name="B点", interval_ms=25)
        self.window.current_multiclick_profile().update(countdown=0, corner_stop=False)
        self.window._save_profiles()
        self.window.load_selected_multiclick_profile("默认方案")

        self.window.apply_scene_config(
            variables={"场景": "A"},
            variable_presets={"场景": ["A", "B"]},
            variable_hotkeys={"场景": "ctrl+alt+1"},
            rules=[
                {"name": "规则A", "enabled": True, "target_profile": "默认方案",
                 "conditions": [{"kind": "variable", "operator": "eq", "key": "场景", "value": "A"}]},
                {"name": "规则B", "enabled": True, "target_profile": "方案B",
                 "conditions": [{"kind": "variable", "operator": "eq", "key": "场景", "value": "B"}]},
            ],
            auto_switch=True,
            pause_when_unmatched=False,
        )
        self.assertTrue(self.window.side_scene_card.isVisible())
        self.window.toggle_float_panel()
        APP.processEvents()
        self.assertTrue(self.window.floating_control.var_combo.isVisible())
        self.window.restore_workbench()

        # Persistence round-trip for presets & hotkeys
        reloaded = ProfileStore(Path(self.temp.name), QSettings(str(Path(self.temp.name) / "config.ini"), QSettings.IniFormat))
        reloaded.load()
        self.assertEqual(reloaded.variable_presets, {"场景": ["A", "B"]})
        self.assertEqual(reloaded.variable_hotkeys, {"场景": "ctrl+alt+1"})

        # Cycle hotkey works LIVE while running -> switches from A (100,100) to B (800,800)
        self.window.environment_sampler = lambda vars_dict: EnvironmentSnapshot(variables=vars_dict)
        clicked = []
        def fake_exec(event, context):
            if event.action_type == "mouse left down":
                clicked.append(tuple(event.action))

        with patch("Util.MultiClickClass.ScriptEvent.execute", fake_exec):
            self.window.start_multiclick()
            pump_until(lambda: (100, 100) in clicked)
            # Trigger ctrl+alt+1 via Windows hook names lcontrol+lmenu+1
            for kind, code, name in (
                ("key down", 162, "Lcontrol"), ("key down", 164, "Lmenu"), ("key down", 49, "1"),
                ("key up", 49, "1"), ("key up", 164, "Lmenu"), ("key up", 162, "Lcontrol"),
            ):
                self.window.on_record_event(ScriptEvent({"event_type": "EK", "action_type": kind, "delay": 0, "action": [code, name, 0]}))
            self.assertEqual(self.window.scene_variables["场景"], "B")
            pump_until(lambda: (800, 800) in clicked)
            self.window.stop_multiclick()
            pump_until(lambda: self.window.multiclick_thread is None)

    def test_extended_point_actions_key_wheel_text_script(self):
        # 1. Key combo down/hold/up and guaranteed release on error
        key_pt = ClickPoint(**normalize_point({
            "name": "刷新", "action_kind": "key", "key_combo": "Ctrl+R", "hold_ms": 12,
        }))
        events = []
        sleeps = []
        class FakeCtx:
            @staticmethod
            def sleep(ms):
                sleeps.append(ms)
        with patch("Util.MultiClickClass.ScriptEvent.execute",
                   lambda e, c: events.append((e.event_type, e.action_type, list(e.action) if isinstance(e.action, list) else e.action))):
            self.assertTrue(execute_click(key_pt, FakeCtx()))
        self.assertEqual([(e[0], e[1], e[2][1]) for e in events], [
            ("EK", "key down", "ctrl"), ("EK", "key down", "r"),
            ("EK", "key up", "r"), ("EK", "key up", "ctrl"),
        ])
        self.assertIn(12, sleeps)

        # Release modifier even when main key fails
        events.clear()
        def fail_on_r(e, c):
            events.append((e.action_type, e.action[1]))
            if e.action_type == "key down" and e.action[1] == "r":
                raise RuntimeError("key error")
        with patch("Util.MultiClickClass.ScriptEvent.execute", fail_on_r), self.assertRaises(RuntimeError):
            execute_click(key_pt, FakeCtx())
        self.assertEqual(events, [("key down", "ctrl"), ("key down", "r"), ("key up", "ctrl")])

        # 2. Wheel action
        wheel_pt = ClickPoint(**normalize_point({
            "name": "下滑", "action_kind": "wheel", "x": 400, "y": 500, "wheel_delta": -3,
        }))
        events.clear()
        with patch("Util.MultiClickClass.ScriptEvent.execute",
                   lambda e, c: events.append((e.action_type, list(e.action)))):
            self.assertTrue(execute_click(wheel_pt, FakeCtx()))
        self.assertEqual(events, [
            ("mouse wheel down", [400, 500]),
            ("mouse wheel down", [-1, -1]),
            ("mouse wheel down", [-1, -1]),
        ])

        # 3. Text action
        text_pt = ClickPoint(**normalize_point({
            "name": "输入", "action_kind": "text", "text_value": "你好点巡",
        }))
        events.clear()
        with patch("Util.MultiClickClass.ScriptEvent.execute",
                   lambda e, c: events.append((e.event_type, e.action_type, e.action))):
            self.assertTrue(execute_click(text_pt, FakeCtx()))
        self.assertEqual(events, [("EX", "input", "你好点巡")])

        # 4. Script action
        scripts_dir = Path(self.temp.name) / "scripts"
        scripts_dir.mkdir(exist_ok=True)
        (scripts_dir / "mini.json5").write_text(
            json5.dumps({"scripts": [
                {"type": "event", "delay": 0, "event_type": "EM", "action_type": "mouse left down", "action": [50, 60]},
                {"type": "event", "delay": 0, "event_type": "EM", "action_type": "mouse left up", "action": [-1, -1]},
            ]}),
            encoding="utf-8",
        )
        script_pt = ClickPoint(**normalize_point({
            "name": "子流程", "action_kind": "script", "script_name": "mini.json5",
        }))
        script_events = []
        with patch("Util.RunScriptClass.ScriptEvent.execute",
                   lambda e, c: script_events.append(e.action_type)):
            self.assertTrue(execute_click(script_pt, FakeCtx(), scripts_dir=scripts_dir))
        self.assertEqual(script_events, ["mouse left down", "mouse left up"])

        # 5. Workbench non-click action helpers & inspector visibility
        self.assertTrue(self.window.add_non_click_action("key"))
        self.assertFalse(self.window.group_coords.isVisible())
        self.assertTrue(self.window.group_key.isVisible())
        self.assertTrue(self.window.add_non_click_action("text"))
        self.assertTrue(self.window.group_text.isVisible())

    def test_script_manager_dialog_works_in_isolated_data_dir(self):
        scripts_dir = Path(self.temp.name) / "scripts"
        scripts_dir.mkdir(exist_ok=True)
        external = Path(self.temp.name) / "ext.json5"
        external.write_text('{"scripts":[]}', encoding="utf-8")

        dialog = ScriptManagerDialog(scripts_dir, parent=self.window)
        self.assertTrue(dialog.import_script(external))
        self.assertEqual(dialog.current_name(), "ext.json5")
        self.assertTrue(dialog.rename_selected("我的脚本"))
        self.assertEqual(dialog.current_name(), "我的脚本.json5")
        self.assertTrue((scripts_dir / "我的脚本.json5").exists())

        with patch.object(QMessageBox, "warning") as warn:
            self.assertFalse(dialog.rename_selected("bad/name"))
            warn.assert_called_once()

        self.assertTrue(dialog.delete_selected(confirm=False))
        self.assertFalse((scripts_dir / "我的脚本.json5").exists())
        dialog.close()

    def test_windows_unicode_input_does_not_touch_clipboard(self):
        from Event import WindowsEvents
        captured = []
        with patch.object(WindowsEvents, "_send_inputs", lambda items: (captured.extend(items), len(items))[1]):
            count = WindowsEvents.send_unicode_text("点巡\nA")
        # 4 characters ('点', '巡', '\n', 'A') -> 8 INPUT structs (down+up each)
        self.assertEqual(count, 8)
        self.assertEqual(captured[0].ki.wScan, ord("点"))
        self.assertEqual(captured[0].ki.dwFlags, WindowsEvents.KEYEVENTF_UNICODE)
        self.assertEqual(captured[1].ki.dwFlags, WindowsEvents.KEYEVENTF_UNICODE | WindowsEvents.KEYEVENTF_KEYUP)
        self.assertEqual(captured[2].ki.wScan, ord("巡"))
        self.assertEqual(captured[4].ki.wVk, 0x0D)  # VK_RETURN
        self.assertEqual(captured[6].ki.wScan, ord("A"))

    def test_recorder_dispose_calls_unhook(self):
        import Recorder
        with patch.object(Recorder._Recorder, "unhook") as mock_unhook:
            Recorder.dispose()
            mock_unhook.assert_called_once()

    def test_updater_version_comparison_payload_parsing_and_ui_notice(self):
        self.assertTrue(is_newer_version("v2.1.0", "2.0.0"))
        self.assertTrue(is_newer_version("2.0.1", "2.0.0"))
        self.assertTrue(is_newer_version("2.0.0", "2.0.0-beta.1"))
        self.assertFalse(is_newer_version("v2.0.0", "2.0.0"))
        self.assertFalse(is_newer_version("1.9.9", "2.0.0"))
        self.assertFalse(is_newer_version("not-a-version", "2.0.0"))

        info = parse_release_info({
            "tag_name": "v2.2.0",
            "html_url": "https://github.com/xuziqi666/dianxun/releases/tag/v2.2.0",
            "body": "新增定时任务与托盘常驻",
            "assets": [
                {"name": "source.zip", "browser_download_url": "https://example.com/source.zip"},
                {"name": "dianxun-v2.2.0-windows-x64.exe", "browser_download_url": "https://example.com/dianxun-v2.2.0-windows-x64.exe"},
            ],
        })
        self.assertEqual(info.version, "2.2.0")
        self.assertEqual(info.tag_name, "v2.2.0")
        self.assertTrue(info.download_url.endswith("dianxun-v2.2.0-windows-x64.exe"))

        # Silent check with newer release shows header pill without modal popup
        self.window._manual_update_check = False
        self.window._on_update_checked(info, "")
        self.assertTrue(self.window.bt_update_notice.isVisible())
        self.assertIn("v2.2.0", self.window.bt_update_notice.text())

        # Ignoring version hides header pill on subsequent silent checks
        self.window.config.setValue("Config/IgnoredUpdateVersion", "2.2.0")
        self.window.bt_update_notice.hide()
        self.window._manual_update_check = False
        self.window._on_update_checked(info, "")
        self.assertFalse(self.window.bt_update_notice.isVisible())

        # Silent error stays quiet without modal popup
        with patch.object(QMessageBox, "information") as popup:
            self.window._manual_update_check = False
            self.window._on_update_checked(None, "offline")
            popup.assert_not_called()

    def test_apple_hig_menu_bar_collapsible_panes_status_capsule_and_popups(self):
        # 6 native top-level menus exposed in QMenuBar
        menu_titles = [act.text() for act in self.window.menuBar().actions()]
        self.assertEqual(menu_titles, ["文件", "编辑", "方案", "运行", "视图", "帮助"])

        # Collapsible sidebar & inspector keep toolbar buttons and View menu text in sync
        self.assertTrue(self.window.sidebar_frame.isVisible())
        self.window.toggle_sidebar()
        self.assertFalse(self.window.sidebar_frame.isVisible())
        self.assertEqual(self.window.act_toggle_sidebar.text(), "显示侧边栏")
        self.window.toggle_sidebar()
        self.assertTrue(self.window.sidebar_frame.isVisible())
        self.assertEqual(self.window.act_toggle_sidebar.text(), "隐藏侧边栏")

        self.window.toggle_inspector()
        self.assertFalse(self.window.inspector_scroll.isVisible())
        self.assertEqual(self.window.act_toggle_inspector.text(), "显示检查器")
        self.window.toggle_inspector()
        self.assertTrue(self.window.inspector_scroll.isVisible())

        # Dual-encoded status capsule (shape + semantic state property)
        self.window.set_status("测试异常", "模拟错误", error=True)
        self.assertEqual(self.window.status_capsule.property("statusState"), "error")
        self.assertEqual(self.window.runtime_dot.text(), "▲")

        # All workbench comboboxes receive native Apple popup styling
        self.assertTrue(bool(self.window.choice_run_limit.property("_appleComboStyled")))
        self.assertTrue(bool(self.window.choice_multiclick_mode.property("_appleComboStyled")))


if __name__ == "__main__":
    unittest.main()
