# -*- coding: utf-8 -*-
"""点巡 workbench and recorder integration."""
import copy
import datetime
from pathlib import Path
import sys
import threading
from dataclasses import asdict, replace

import json5
from loguru import logger
from PySide6.QtCore import Qt, QSettings, QSignalBlocker, QSize, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QFont, QIcon, QKeySequence, QShortcut
from PySide6.QtMultimedia import QSoundEffect
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
    QFormLayout, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidgetItem,
    QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QSlider,
    QSpinBox, QVBoxLayout, QWidget,
)

import Recorder
from Event import ScriptEvent, is_multiple_monitor
from Plugin.Manager import PluginManager
from UIWorkbench import (FloatingControlWindow, PointRow, WORKBENCH_STYLE,
                         build_workbench, button, field, icon,
                         install_apple_popups, label)
from Util.Global import State
from Util.Keys import canonical_combo, format_key_combo
from Util.MultiClickClass import ClickPoint, MultiClickClass, ResolvedRunPlan, describe_point_action, execute_click
from Util.Profiles import normalize_point, normalize_profile
from Util.ProfileStore import ProfileStore, normalize_variable_hotkeys, normalize_variable_presets
from Util.Rules import normalize_rules, normalize_variables, resolve_scene, sample_environment
from Util.RunScriptClass import RunScriptClass
from Util.SceneRulesDialog import SceneRulesDialog
from Util.Screen import PickPointOverlay, PickWindowOverlay, PointMarkerOverlay, logical_to_physical
from Util.ScriptManagerDialog import ScriptManagerDialog
from Util.Updater import (
    APP_VERSION, LATEST_RELEASE_API, RELEASES_PAGE_URL, UpdateCheckThread,
    UpdateInfo, is_newer_version,
)
from Util.WindowTarget import CoordinateMapper


def to_abs_path(*paths):
    root = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent
    return str(root.joinpath(*paths))


def get_assets_path(*paths):
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    return str(root.joinpath("assets", *paths))


scripts = []
scripts_map = {"current_index": 0, "choice_language": "简体中文"}


def update_script_map():
    scripts_map.update({name: index for index, name in enumerate(scripts)})


class UIFunc(QMainWindow):
    updateStateSignal = Signal(State)

    def __init__(self, app, data_dir=None, enable_hooks=True):
        super().__init__()
        self.app = app
        self.data_dir = Path(data_dir) if data_dir is not None else Path(to_abs_path())
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.config = QSettings(str(self.data_dir / "config.ini"), QSettings.IniFormat)
        self.store = ProfileStore(self.data_dir, self.config)
        self._state_lock = threading.RLock()
        self.environment_sampler = None
        self.scene_rules_dialog = None
        self.running_profile_name = ""
        self.running_rule_name = ""
        self._running_active_row = -1
        self._bound_hwnds = {}
        self._update_thread = None
        self._pending_update = None
        self._manual_update_check = False
        self.state = State.IDLE
        self.closing = False
        self.runthread = None
        self.multiclick_thread = None
        self.multiclick_stopping = False
        self.pick_overlay = None
        self.marker_overlay = None
        self.floating_control = None
        self._picking_restore_float = False
        self._selected_row = -1
        self._populating = False
        self._logs = []
        self._keys_down = set()
        self._consumed_keys = set()
        self.keys_pool = []
        self.hotkey_set_btn = None
        self._hotkey_being_set = None
        self.record = []
        self.actioncount = 0
        self._hooks_enabled = enable_hooks
        self._load_errors = []
        self._hotkeys = {
            "script_start": str(self.config.value("Config/StartHotKey", "f6")).lower(),
            "script_stop": str(self.config.value("Config/StopHotKey", "f9")).lower(),
            "record": str(self.config.value("Config/RecordHotKey", "f10")).lower(),
            "multi_start": str(self.config.value("Config/MultiClickStartHotKey", "f7")).lower(),
            "multi_stop": str(self.config.value("Config/MultiClickStopHotKey", "f8")).lower(),
            "pick": str(self.config.value("Config/MultiClickPickHotKey", "f4")).lower(),
        }
        self._sync_hotkey_values()
        self.load_multiclick_profiles()
        self.multiclick_points = [ClickPoint(**point) for point in self.current_multiclick_profile()["points"]]
        self._selected_row = 0 if self.multiclick_points else -1
        build_workbench(self)
        self._build_script_page()
        self._build_settings_dialog()
        self._connect_workbench()
        self._build_menu_bar()
        install_apple_popups(self)
        self.player = QSoundEffect(self)
        self.player.setVolume(self.volumeSlider.value() / 100)
        self.volumeSlider.valueChanged.connect(lambda value: self.player.setVolume(value / 100))
        self._refresh_all()
        self.setWindowTitle("点巡")
        window_icon = get_assets_path("Mondrian.ico")
        self.setWindowIcon(QIcon(window_icon if Path(window_icon).exists() else to_abs_path("Mondrian.ico")))
        self.setFont(QFont("Microsoft YaHei UI", 10))
        self._configure_logging()
        PluginManager.reload()
        if enable_hooks:
            Recorder.setuphook()
            Recorder.set_callback(self.on_record_event)
            Recorder.set_cursor_pose_change(self.cursor_pos_change)
            Recorder.set_interval(self.mouse_move_interval_ms.value())
        for error in self._load_errors:
            self.append_log(error)
        if self._load_errors:
            self.set_status("部分方案未能加载", "；".join(self._load_errors), error=True)
        self._runtime_timer = QTimer(self)
        self._runtime_timer.setInterval(200)
        self._runtime_timer.timeout.connect(self._tick_runtime)
        self._runtime_timer.start()
        if enable_hooks and self._auto_check_update_enabled():
            QTimer.singleShot(1800, lambda: self.check_for_updates(manual=False))

    def _configure_logging(self):
        log_dir = self.data_dir / "logs"
        log_dir.mkdir(exist_ok=True)
        self._log_sink = logger.add(str(log_dir / "{time:YYYY-MM-DD}.log"),
                                    rotation="20 MB", retention=10, level="INFO")

    def _connect_workbench(self):
        self.profile_list_widget.currentItemChanged.connect(self._on_profile_item_changed)
        self.point_list_widget.currentRowChanged.connect(self._on_workbench_point_selected)
        self.point_list_widget.orderChanged.connect(self.reorder_click_points)
        self.bt_profile_new.clicked.connect(self.new_multiclick_profile)
        self.bt_profile_import.clicked.connect(self.import_multiclick_profile)
        self.bt_workbench_export.clicked.connect(self.export_multiclick_profile)
        self.bt_multiclick_pick.clicked.connect(self.pick_click_point)
        self.bt_empty_add.clicked.connect(self.pick_click_point)
        self.bt_multiclick_mark.clicked.connect(self.show_point_markers)
        self.bt_repick_point.clicked.connect(self.repick_click_point)
        self.bt_inspector_test.clicked.connect(self.test_selected_click_point)
        self.bt_point_up.clicked.connect(lambda: self.move_click_point(-1))
        self.bt_point_down.clicked.connect(lambda: self.move_click_point(1))
        self.bt_point_copy.clicked.connect(self.duplicate_click_point)
        self.bt_point_delete.clicked.connect(self.delete_selected_click_point)
        self.bt_undo.clicked.connect(self.undo_multiclick_edit)
        self.bt_multiclick_start.clicked.connect(self.toggle_multiclick_start)
        self.bt_multiclick_stop.clicked.connect(self.stop_multiclick)
        self.bt_update_notice.clicked.connect(self.show_update_dialog)
        self.bt_workbench_log.clicked.connect(self.show_multiclick_log)
        self.bt_workbench_float.clicked.connect(self.toggle_float_panel)
        self.bt_scene_rules.clicked.connect(self.show_scene_rules)
        self.bt_script_page.clicked.connect(lambda: self.show_page(1))
        self.bt_settings.clicked.connect(self.show_run_settings)
        self.bt_run_options.clicked.connect(self.show_run_settings)
        self.bt_help.clicked.connect(self.show_help)
        self.bt_toggle_sidebar.clicked.connect(self.toggle_sidebar)
        self.bt_toggle_inspector.clicked.connect(self.toggle_inspector)
        self.choice_multiclick_mode.activated.connect(self._change_mode)
        self.choice_run_limit.activated.connect(self._change_limit_type)
        self.spin_run_limit.editingFinished.connect(self._change_limit_value)
        self.choice_coord_mode.activated.connect(self._change_coord_mode)
        self.bt_pick_window.clicked.connect(self.pick_target_window)
        self.check_auto_switch.clicked.connect(self._toggle_auto_switch)
        self.side_var_key.activated.connect(self._on_sidebar_var_key_changed)
        self.side_var_val.activated.connect(self._on_sidebar_var_val_committed)
        if self.side_var_val.lineEdit():
            self.side_var_val.lineEdit().editingFinished.connect(self._on_sidebar_var_val_committed)
        for control in (self.edit_point_name, self.spin_point_x, self.spin_point_y,
                        self.spin_point_min, self.spin_point_max,
                        self.spin_point_jitter, self.spin_point_hold,
                        self.spin_wheel_steps, self.edit_point_text):
            control.editingFinished.connect(self._apply_inspector_edits)
        self.choice_point_action_kind.activated.connect(self._on_action_kind_changed)
        self.choice_point_button.activated.connect(self._apply_inspector_edits)
        self.choice_point_type.activated.connect(self._apply_inspector_edits)
        self.choice_wheel_dir.activated.connect(self._apply_inspector_edits)
        self.choice_point_script.activated.connect(self._apply_inspector_edits)
        self.edit_point_key.comboCaptured.connect(self._apply_inspector_edits)

        self.profile_menu = QMenu(self)
        for text, method in (("复制方案", self.duplicate_current_multiclick_profile),
                             ("重命名方案", self.rename_multiclick_profile),
                             ("保存方案", self.save_current_multiclick_profile),
                             ("导出方案…", self.export_multiclick_profile),
                             ("删除方案", self.delete_current_multiclick_profile)):
            self.profile_menu.addAction(text, method)
        self.bt_profile_more.setMenu(self.profile_menu)
        point_menu = QMenu(self)
        point_menu.addAction("连续采点", self.start_stream_pick_points)
        point_menu.addAction("添加鼠标当前位置", self.add_current_click_point)
        point_menu.addAction("重新拾取选中点位", self.repick_click_point)
        point_menu.addSeparator()
        point_menu.addAction("添加键盘按键动作", lambda: self.add_non_click_action("key"))
        point_menu.addAction("添加鼠标滚轮动作", lambda: self.add_non_click_action("wheel"))
        point_menu.addAction("添加文本输入动作", lambda: self.add_non_click_action("text"))
        point_menu.addAction("添加运行脚本动作", lambda: self.add_non_click_action("script"))
        point_menu.addSeparator()
        point_menu.addAction("全部启用点位", lambda: self.set_all_points_enabled(True))
        point_menu.addAction("全部停用点位", lambda: self.set_all_points_enabled(False))
        point_menu.addAction("批量修改间隔与拟真…", self.show_batch_edit_dialog)
        self.bt_point_more.setMenu(point_menu)
        self._shortcuts = []
        for keys, method in (("Ctrl+S", self.save_current_multiclick_profile),
                             ("Ctrl+Z", self.undo_multiclick_edit),
                             ("Ctrl+Alt+S", self.toggle_sidebar),
                             ("Ctrl+Alt+I", self.toggle_inspector),
                             ("Delete", self._delete_shortcut)):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.activated.connect(method)
            self._shortcuts.append(shortcut)

    def _build_menu_bar(self):
        bar = self.menuBar()
        bar.clear()

        file_menu = bar.addMenu("文件")
        file_menu.addAction("新建方案…", self.new_multiclick_profile)
        file_menu.addAction("导入方案…", self.import_multiclick_profile)
        file_menu.addAction("导出方案…", self.export_multiclick_profile)
        file_menu.addSeparator()
        file_menu.addAction("保存当前方案", self.save_current_multiclick_profile)
        file_menu.addAction("管理录制脚本…", self.OnBtOpenScriptFilesButton)
        file_menu.addSeparator()
        file_menu.addAction("退出", self.close)

        edit_menu = bar.addMenu("编辑")
        edit_menu.addAction("撤销编辑", self.undo_multiclick_edit)
        edit_menu.addSeparator()
        edit_menu.addAction("添加点击点位", self.pick_click_point)
        edit_menu.addAction("连续采点", self.start_stream_pick_points)
        edit_menu.addAction("添加键盘按键动作", lambda: self.add_non_click_action("key"))
        edit_menu.addAction("添加鼠标滚轮动作", lambda: self.add_non_click_action("wheel"))
        edit_menu.addAction("添加文本输入动作", lambda: self.add_non_click_action("text"))
        edit_menu.addSeparator()
        edit_menu.addAction("批量修改间隔与拟真…", self.show_batch_edit_dialog)
        edit_menu.addAction("删除选中点位", self.delete_selected_click_point)

        profile_menu = bar.addMenu("方案")
        profile_menu.addAction("复制当前方案", self.duplicate_current_multiclick_profile)
        profile_menu.addAction("重命名方案…", self.rename_multiclick_profile)
        profile_menu.addAction("删除当前方案…", self.delete_current_multiclick_profile)
        profile_menu.addSeparator()
        profile_menu.addAction("变量与自动切换规则…", self.show_scene_rules)

        run_menu = bar.addMenu("运行")
        run_menu.addAction("开始 / 暂停运行", self.toggle_multiclick_start)
        run_menu.addAction("停止运行", self.stop_multiclick)
        run_menu.addSeparator()
        run_menu.addAction("预览屏幕点位标记", self.show_point_markers)
        run_menu.addAction("运行与快捷键设置…", self.show_run_settings)
        run_menu.addAction("查看运行记录…", self.show_multiclick_log)

        view_menu = bar.addMenu("视图")
        self.act_toggle_sidebar = view_menu.addAction("隐藏侧边栏", self.toggle_sidebar)
        self.act_toggle_inspector = view_menu.addAction("隐藏检查器", self.toggle_inspector)
        view_menu.addSeparator()
        view_menu.addAction("切换至悬浮控制", self.toggle_float_panel)
        view_menu.addSeparator()
        view_menu.addAction("自动点击工作台", lambda: self.show_page(0))
        view_menu.addAction("脚本录制与运行", lambda: self.show_page(1))

        help_menu = bar.addMenu("帮助")
        help_menu.addAction("点巡使用说明", self.show_help)
        help_menu.addAction("检查更新…", lambda: self.check_for_updates(manual=True))

    def toggle_sidebar(self):
        visible = not self.sidebar_frame.isVisible()
        self.sidebar_frame.setVisible(visible)
        self.bt_toggle_sidebar.setChecked(visible)
        if hasattr(self, "act_toggle_sidebar"):
            self.act_toggle_sidebar.setText("隐藏侧边栏" if visible else "显示侧边栏")

    def toggle_inspector(self):
        visible = not self.inspector_scroll.isVisible()
        self.inspector_scroll.setVisible(visible)
        self.bt_toggle_inspector.setChecked(visible)
        if hasattr(self, "act_toggle_inspector"):
            self.act_toggle_inspector.setText("隐藏检查器" if visible else "显示检查器")

    def _build_script_page(self):
        layout = QVBoxLayout(self.script_tab)
        layout.setContentsMargins(28, 24, 28, 20)
        layout.setSpacing(16)
        header = QHBoxLayout()
        back = button("返回自动点击", "window")
        back.clicked.connect(lambda: self.show_page(0))
        header.addWidget(back)
        header.addWidget(label("脚本录制与运行", "inspectorTitle"))
        header.addStretch()
        layout.addLayout(header)
        layout.addWidget(label("录制鼠标与键盘操作，再按所选次数执行。", "mutedText"))
        fields = QHBoxLayout()
        self.choice_script = QComboBox()
        self.choice_script.setMinimumWidth(200)
        self.refresh_scripts()
        self.stimes = QSpinBox()
        self.stimes.setRange(0, 99999)
        self.stimes.setValue(int(self.config.value("Config/LoopTimes", 1)))
        self.stimes.setSpecialValueText("无限循环")
        self.mouse_move_interval_ms = QSpinBox()
        self.mouse_move_interval_ms.setRange(1, 1000)
        self.mouse_move_interval_ms.setValue(int(self.config.value("Config/Precision", 200)))
        self.mouse_move_interval_ms.setSuffix(" ms")
        self.bt_open_script_files = button("管理脚本")
        self.bt_refresh_scripts = button("刷新列表")
        fields.addWidget(field("脚本", self.choice_script), 2)
        fields.addWidget(field("执行次数 · 0 为无限", self.stimes), 1)
        fields.addWidget(field("录制鼠标轨迹间隔", self.mouse_move_interval_ms), 1)
        fields.addWidget(self.bt_open_script_files, 0, Qt.AlignBottom)
        fields.addWidget(self.bt_refresh_scripts, 0, Qt.AlignBottom)
        layout.addLayout(fields)
        actions = QHBoxLayout()
        self.btrecord = button("开始录制  F10", "mouse")
        self.btpauserecord = button("暂停录制", "pause")
        self.btrun = button("运行脚本  F6", "play", "primaryButton")
        self.bt_script_stop = button("停止  F9", "stop", "dangerButton")
        for control in (self.btrecord, self.btpauserecord, self.btrun, self.bt_script_stop):
            actions.addWidget(control)
        actions.addStretch()
        actions.addWidget(label("提示音", "fieldLabel"))
        self.volumeSlider = QSlider(Qt.Horizontal)
        self.volumeSlider.setRange(0, 100)
        self.volumeSlider.setFixedWidth(90)
        self.volumeSlider.setValue(50)
        actions.addWidget(self.volumeSlider)
        layout.addLayout(actions)
        self.script_status_label = label("请选择脚本，或录制一组操作。", "runtimeTitle")
        self.script_error_label = label("", "errorMessage")
        self.script_error_label.setWordWrap(True)
        self.script_error_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.script_error_label.hide()
        layout.addWidget(self.script_status_label)
        layout.addWidget(self.script_error_label)
        self.textlog = QPlainTextEdit()
        self.textlog.setReadOnly(True)
        self.textlog.setPlaceholderText("运行过程与具体错误会显示在这里")
        self.textlog.document().setMaximumBlockCount(2000)
        layout.addWidget(self.textlog, 1)
        self.label_cursor_pos = label("鼠标位置：—", "mutedText")
        layout.addWidget(self.label_cursor_pos)
        self.btrecord.clicked.connect(self.OnBtrecordButton)
        self.btpauserecord.clicked.connect(self.pauseRecordMethod)
        self.btrun.clicked.connect(self.OnBtrunButton)
        self.bt_script_stop.clicked.connect(self.stop_script)
        self.bt_open_script_files.clicked.connect(self.OnBtOpenScriptFilesButton)
        self.bt_refresh_scripts.clicked.connect(self.refresh_scripts)
        self.stimes.valueChanged.connect(self._save_script_config)
        self.choice_script.currentTextChanged.connect(self._save_script_config)
        self.mouse_move_interval_ms.valueChanged.connect(self._save_script_config)
        self.mouse_move_interval_ms.valueChanged.connect(Recorder.set_interval)

    def _build_settings_dialog(self):
        self.settings_dialog = QDialog(self)
        self.settings_dialog.setWindowTitle("快捷键与运行设置")
        self.settings_dialog.setMinimumWidth(420)
        layout = QVBoxLayout(self.settings_dialog)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(13)
        layout.addWidget(label("运行设置", "inspectorTitle"))
        form = QFormLayout()
        self.spin_countdown = QSpinBox()
        self.spin_countdown.setRange(0, 60)
        self.spin_countdown.setSuffix(" 秒")
        self.spin_max_duration = QSpinBox()
        self.spin_max_duration.setRange(0, 86400)
        self.spin_max_duration.setSuffix(" 秒")
        self.spin_max_duration.setSpecialValueText("不限")
        self.spin_max_clicks = QSpinBox()
        self.spin_max_clicks.setRange(0, 9999999)
        self.spin_max_clicks.setSpecialValueText("不限")
        self.spin_max_rounds = QSpinBox()
        self.spin_max_rounds.setRange(0, 9999999)
        self.spin_max_rounds.setSpecialValueText("不限")
        self.check_corner_stop = QCheckBox("鼠标移到屏幕左上角时停止")
        form.addRow("启动前倒计时", self.spin_countdown)
        form.addRow("最长运行", self.spin_max_duration)
        form.addRow("最多点击动作", self.spin_max_clicks)
        form.addRow("最多轮数", self.spin_max_rounds)
        form.addRow("", self.check_corner_stop)
        layout.addLayout(form)
        note = label("多个结束条件同时设置时，达到任意一项即结束。暂停期间不计入运行时长。", "smallNote")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addWidget(label("全局快捷键 · 点击按钮后按新组合键", "sectionLabel"))
        hotkeys = QFormLayout()
        self.hotkey_buttons = {}
        for key, caption in (("multi_start", "自动点击：开始 / 暂停"), ("multi_stop", "停止任务"),
                             ("pick", "连续采点"), ("script_start", "脚本：运行 / 暂停"),
                             ("script_stop", "停止脚本"), ("record", "录制 / 暂停录制")):
            control = button(self._hotkeys[key].upper())
            control.clicked.connect(lambda checked=False, k=key: self.OnHotkeyButton(self.hotkey_buttons[k], k))
            self.hotkey_buttons[key] = control
            hotkeys.addRow(caption, control)
        self.hotkey_start = self.hotkey_buttons["script_start"]
        self.hotkey_stop = self.hotkey_buttons["script_stop"]
        self.hotkey_record = self.hotkey_buttons["record"]
        self.hotkey_multiclick_start = self.hotkey_buttons["multi_start"]
        self.hotkey_multiclick_stop = self.hotkey_buttons["multi_stop"]
        layout.addLayout(hotkeys)
        self.hotkey_hint = label("Esc 可取消正在设置的快捷键。", "smallNote")
        self.hotkey_hint.setWordWrap(True)
        layout.addWidget(self.hotkey_hint)

        layout.addWidget(label("版本与更新", "sectionLabel"))
        update_row = QHBoxLayout()
        self.check_auto_update = QCheckBox("启动时自动检查新版本")
        self.check_auto_update.setChecked(self._auto_check_update_enabled())
        self.bt_check_update = button(f"检查更新 (v{APP_VERSION})")
        update_row.addWidget(self.check_auto_update)
        update_row.addStretch()
        update_row.addWidget(self.bt_check_update)
        layout.addLayout(update_row)
        self.update_status_label = label("", "smallNote")
        self.update_status_label.setWordWrap(True)
        layout.addWidget(self.update_status_label)
        self.check_auto_update.clicked.connect(self._toggle_auto_update)
        self.bt_check_update.clicked.connect(lambda: self.check_for_updates(manual=True))

        close = QDialogButtonBox(QDialogButtonBox.Close)
        close.button(QDialogButtonBox.Close).setText("完成")
        close.rejected.connect(self.settings_dialog.close)
        layout.addWidget(close)
        self.settings_dialog.finished.connect(self._cancel_hotkey_setting)
        for spin in (self.spin_countdown, self.spin_max_duration,
                     self.spin_max_clicks, self.spin_max_rounds):
            spin.editingFinished.connect(self._apply_run_settings)
        self.check_corner_stop.clicked.connect(self._apply_run_settings)

    @property
    def multiclick_profiles(self):
        return self.store.profiles

    @multiclick_profiles.setter
    def multiclick_profiles(self, value):
        with self._state_lock:
            self.store.profiles = value

    @property
    def active_profile_name(self):
        return self.store.active_name

    @active_profile_name.setter
    def active_profile_name(self, value):
        with self._state_lock:
            self.store.active_name = value

    @property
    def _history(self):
        return self.store._history

    @_history.setter
    def _history(self, value):
        self.store._history = value

    @property
    def scene_variables(self):
        return self.store.variables

    @property
    def scene_rules(self):
        return self.store.rules

    @property
    def auto_switch_enabled(self):
        return self.store.auto_switch

    def load_multiclick_profiles(self):
        with self._state_lock:
            self.store.load()
            self._load_errors = list(self.store.load_errors)

    def current_multiclick_profile_name(self):
        return self.active_profile_name

    def current_multiclick_profile(self):
        return self.multiclick_profiles[self.active_profile_name]

    def serialize_multiclick_points(self):
        return [asdict(point) for point in self.multiclick_points]

    def make_multiclick_profile(self):
        profile = copy.deepcopy(self.current_multiclick_profile())
        profile["points"] = self.serialize_multiclick_points()
        return normalize_profile(profile)

    def collect_multiclick_points(self):
        return [replace(point) for point in self.multiclick_points]

    def multiclick_points_valid(self):
        try:
            self.make_multiclick_profile()
            return True
        except (ValueError, TypeError) as exc:
            self.set_status("点位配置无效", str(exc), error=True)
            return False

    def _save_profiles(self):
        with self._state_lock:
            success, error_msg = self.store.save()
        self.save_status_label.setText("✓ 已保存" if success else "保存失败")
        if not success:
            self.set_status("方案保存失败", error_msg or "无法写入配置文件，请检查目录是否可写。", error=True)
            self.append_log(f"方案保存失败：{error_msg}")
        return success

    def save_current_multiclick_profile(self):
        if self.state != State.IDLE or self.pick_overlay:
            return False
        try:
            with self._state_lock:
                self.multiclick_profiles[self.active_profile_name] = self.make_multiclick_profile()
        except (ValueError, TypeError) as exc:
            self.set_status("方案未保存", str(exc), error=True)
            return False
        return self._save_profiles()

    def onconfigchange(self, *args):
        if self.state == State.IDLE and not self._populating:
            self.save_current_multiclick_profile()

    def _remember(self):
        self.store.push_undo(self.make_multiclick_profile())

    def _commit_points(self):
        self.multiclick_profiles[self.active_profile_name]["points"] = self.serialize_multiclick_points()
        saved = self._save_profiles()
        self._refresh_all(reset_status=True)
        if not saved:
            self.set_status("方案保存失败", "当前修改尚未写入磁盘", error=True)

    def _refresh_all(self, reset_status=False):
        self._refresh_profile_list()
        self._refresh_sidebar_scene_card()
        self._refresh_workbench_points()
        self._populate_point_inspector()
        self._refresh_run_options()
        self._update_controls()
        if reset_status or self.runtime_title.text() == "等待添加点位":
            self._show_ready_status()

    def _refresh_profile_list(self):
        blocker = QSignalBlocker(self.profile_list_widget)
        self.profile_list_widget.clear()
        for name, profile in self.multiclick_profiles.items():
            count = len(profile["points"])
            hk = format_key_combo(profile.get("switch_hotkey", ""))
            hk_tag = f"  [{hk}]" if hk else ""
            item = QListWidgetItem(icon("layers"), f"{name}{hk_tag}   {count or '—'}")
            item.setData(Qt.UserRole, name)
            item.setToolTip(f"{name}（快捷键：{hk}）" if hk else name)
            self.profile_list_widget.addItem(item)
            if name == self.active_profile_name:
                self.profile_list_widget.setCurrentItem(item)
        del blocker
        self.workbench_task_title.setText(self.active_profile_name)
        self.workbench_task_title.setToolTip(self.active_profile_name)
        self.profile_list_widget.setMaximumHeight(max(115, min(280, len(self.multiclick_profiles) * 46 + 8)))

    def primary_quick_variable(self):
        for key, presets in self.store.variable_presets.items():
            if key in self.store.variables and presets:
                return key, list(presets)
        return "", []

    def _refresh_sidebar_scene_card(self):
        has_vars = bool(self.store.variables)
        has_rules = bool(self.store.rules)
        has_content = len(self.multiclick_profiles) > 1 or bool(self.multiclick_points) or has_vars or has_rules
        if not has_content:
            self.side_guide_box.show()
            self.side_scene_card.hide()
            return
        self.side_guide_box.hide()
        self.side_scene_card.show()
        if has_vars:
            k_blocker = QSignalBlocker(self.side_var_key)
            current_key = self.side_var_key.currentData()
            keys = list(self.store.variables.keys())
            self.side_var_key.clear()
            for key in keys:
                hk = format_key_combo(self.store.variable_hotkeys.get(key, ""))
                self.side_var_key.addItem(f"{key} ({hk})" if hk else key, key)
            selected_key = current_key if current_key in keys else keys[0]
            self.side_var_key.setCurrentIndex(keys.index(selected_key))
            del k_blocker
            self.side_var_key.setVisible(len(keys) > 1)
            self.side_scene_title.setText("快捷变量" if len(keys) > 1 else f"变量 · {selected_key}")
            self._populate_sidebar_var_values(selected_key)
            self.side_var_val.show()
        else:
            self.side_scene_title.setText("场景状态")
            self.side_var_key.hide()
            self.side_var_val.hide()
        enabled_rules = sum(1 for r in self.store.rules if r.get("enabled", True))
        if self.store.auto_switch and enabled_rules:
            self.side_scene_summary.setText(f"自动切换已开启 · {enabled_rules} 条规则生效")
        elif enabled_rules:
            self.side_scene_summary.setText(f"已配置 {enabled_rules} 条规则（未开启自动切换）")
        elif has_vars:
            self.side_scene_summary.setText("可在“变量与切换规则”中配置条件路由")
        else:
            total_pts = sum(len(p["points"]) for p in self.multiclick_profiles.values())
            self.side_scene_summary.setText(f"{len(self.multiclick_profiles)} 个方案 · 共 {total_pts} 个动作")

    def _populate_sidebar_var_values(self, key: str):
        v_blocker = QSignalBlocker(self.side_var_val)
        self.side_var_val.clear()
        presets = list(self.store.variable_presets.get(key, []))
        current_val = self.store.variables.get(key, "")
        options = list(dict.fromkeys(([current_val] if current_val and current_val not in presets else []) + presets))
        for opt in options:
            self.side_var_val.addItem(opt, opt)
        self.side_var_val.setCurrentText(current_val)
        del v_blocker

    def _on_sidebar_var_key_changed(self, *args):
        key = self.side_var_key.currentData()
        if key:
            self._populate_sidebar_var_values(key)

    def _on_sidebar_var_val_committed(self, *args):
        key = self.side_var_key.currentData()
        if not key or key not in self.store.variables:
            return
        value = self.side_var_val.currentText().strip()
        if value != self.store.variables.get(key, ""):
            self.set_scene_variable(key, value)

    def _refresh_workbench_points(self):
        blocker = QSignalBlocker(self.point_list_widget)
        scroll = self.point_list_widget.verticalScrollBar().value()
        self.point_list_widget.clear()
        coord_mode = self.current_multiclick_profile().get("coord_mode", "screen")
        for index, point in enumerate(self.multiclick_points):
            item = QListWidgetItem()
            item.setData(Qt.UserRole, index)
            item.setSizeHint(QSize(100, 68))
            self.point_list_widget.addItem(item)
            row = PointRow(index, point, coord_mode=coord_mode)
            row.selected.connect(self._select_workbench_point)
            row.enabledChanged.connect(self._set_point_enabled)
            row.testRequested.connect(self.test_click_point_by_row)
            row.set_locked(self.state != State.IDLE or bool(self.pick_overlay))
            row.set_running_active(index == self._running_active_row and self.state == State.MULTI_RUNNING
                                   and (not self.running_profile_name or self.running_profile_name == self.active_profile_name))
            self.point_list_widget.setItemWidget(item, row)
        self.point_list_widget.setCurrentRow(self._selected_row)
        self.point_list_widget.verticalScrollBar().setValue(scroll)
        del blocker
        self.point_stack.setCurrentIndex(0 if self.multiclick_points else 1)
        self.workbench_point_count.setText(f"点位 / 动作 · {len(self.multiclick_points)} 个")

    def _on_profile_item_changed(self, current, previous):
        if not current or self.state != State.IDLE:
            return
        name = current.data(Qt.UserRole)
        if name == self.active_profile_name:
            return
        self.active_profile_name = name
        self.multiclick_points = [ClickPoint(**point) for point in self.current_multiclick_profile()["points"]]
        self._selected_row = 0 if self.multiclick_points else -1
        self._history.clear()
        self._save_profiles()
        self._refresh_all(reset_status=True)

    def load_selected_multiclick_profile(self, name):
        if name not in self.multiclick_profiles:
            return
        for index in range(self.profile_list_widget.count()):
            item = self.profile_list_widget.item(index)
            if item.data(Qt.UserRole) == name:
                self.profile_list_widget.setCurrentItem(item)
                break

    def _select_workbench_point(self, row):
        self.point_list_widget.setCurrentRow(row)

    def _on_workbench_point_selected(self, row):
        self._selected_row = row if 0 <= row < len(self.multiclick_points) else -1
        self._populate_point_inspector()

    def _sync_inspector_action_visibility(self, kind: str):
        is_click = kind == "click"
        is_key = kind == "key"
        is_wheel = kind == "wheel"
        is_text = kind == "text"
        is_script = kind == "script"
        is_pos = is_click or is_wheel
        self.group_coords.setVisible(is_pos)
        self.group_click.setVisible(is_click)
        self.group_key.setVisible(is_key)
        self.group_wheel.setVisible(is_wheel)
        self.group_text.setVisible(is_text)
        self.group_script.setVisible(is_script)
        self.field_point_jitter.setVisible(is_pos)
        self.field_point_hold.setVisible(is_click or is_key)
        self.group_humanize.setVisible(is_pos or is_key)
        self.group_preview.setVisible(is_pos)

    def _on_action_kind_changed(self, *args):
        if self._populating or self.state != State.IDLE or self.pick_overlay or self._selected_row < 0:
            return
        kind = self.choice_point_action_kind.currentData() or "click"
        self._sync_inspector_action_visibility(kind)
        if kind == "key" and not self.edit_point_key.combo():
            self.edit_point_key.set_combo("enter")
        elif kind == "script" and self.choice_point_script.count() and not self.choice_point_script.currentText():
            self.choice_point_script.setCurrentIndex(0)
        self._apply_inspector_edits()

    def _populate_point_inspector(self):
        controls = (self.edit_point_name, self.choice_point_action_kind, self.spin_point_x, self.spin_point_y,
                    self.choice_point_button, self.choice_point_type,
                    self.spin_point_min, self.spin_point_max,
                    self.spin_point_jitter, self.spin_point_hold,
                    self.edit_point_key, self.choice_wheel_dir, self.spin_wheel_steps,
                    self.edit_point_text, self.choice_point_script)
        blockers = [QSignalBlocker(control) for control in controls]
        valid = 0 <= self._selected_row < len(self.multiclick_points)
        point = self.multiclick_points[self._selected_row] if valid else None
        kind = (getattr(point, "action_kind", "click") or "click") if point else "click"
        self.inspector_badge.setText(f"{self._selected_row + 1:02d}" if valid else "—")
        self.edit_point_name.setText(point.name if point else "")
        self.choice_point_action_kind.setCurrentIndex(max(0, self.choice_point_action_kind.findData(kind)))
        self.spin_point_x.setValue(point.x if point else 0)
        self.spin_point_y.setValue(point.y if point else 0)
        self.choice_point_button.setCurrentIndex(self.choice_point_button.findData(point.button if point else "Left"))
        self.choice_point_type.setCurrentIndex(self.choice_point_type.findData(point.click_type if point else "Single"))
        self.spin_point_min.setValue((point.interval_min_ms or point.interval_ms) if point else 1000)
        self.spin_point_max.setValue((point.interval_max_ms or point.interval_ms) if point else 1000)
        self.spin_point_jitter.setValue(getattr(point, "jitter_px", 0) if point else 0)
        self.spin_point_hold.setValue(getattr(point, "hold_ms", 0) if point else 0)
        self.edit_point_key.set_combo(getattr(point, "key_combo", "") if point else "")
        delta = int(getattr(point, "wheel_delta", -1) or -1) if point else -1
        self.choice_wheel_dir.setCurrentIndex(self.choice_wheel_dir.findData(1 if delta > 0 else -1))
        self.spin_wheel_steps.setValue(max(1, abs(delta)))
        self.edit_point_text.setText(getattr(point, "text_value", "") if point else "")
        script_name = getattr(point, "script_name", "") if point else ""
        if script_name and self.choice_point_script.findText(script_name) < 0:
            self.choice_point_script.addItem(script_name)
        self.choice_point_script.setCurrentText(script_name)
        self._sync_inspector_action_visibility(kind)
        self.target_preview.set_point(point, self.current_coord_mapper())
        del blockers
        self._update_controls()

    def _apply_inspector_edits(self, *args):
        if self._populating or self.state != State.IDLE or self.pick_overlay or self._selected_row < 0:
            return
        point = self.multiclick_points[self._selected_row]
        low, high = self.spin_point_min.value(), self.spin_point_max.value()
        if low > high:
            if self.sender() is self.spin_point_max:
                low = high
            else:
                high = low
        kind = self.choice_point_action_kind.currentData() or "click"
        wheel_dir = int(self.choice_wheel_dir.currentData() or -1)
        wheel_delta = wheel_dir * max(1, self.spin_wheel_steps.value())
        try:
            data = normalize_point({
                **asdict(point),
                "name": self.edit_point_name.text(),
                "action_kind": kind,
                "x": self.spin_point_x.value(), "y": self.spin_point_y.value(),
                "button": self.choice_point_button.currentData(),
                "click_type": self.choice_point_type.currentData(),
                "interval_ms": low, "interval_min_ms": low, "interval_max_ms": high,
                "jitter_px": self.spin_point_jitter.value(),
                "hold_ms": self.spin_point_hold.value(),
                "key_combo": self.edit_point_key.combo(),
                "wheel_delta": wheel_delta,
                "text_value": self.edit_point_text.text(),
                "script_name": self.choice_point_script.currentText(),
            }, self._selected_row + 1)
        except ValueError as exc:
            self._populate_point_inspector()
            self.set_status("点位未修改", str(exc), error=True)
            return
        if data == asdict(point):
            return
        self._remember()
        self.multiclick_points[self._selected_row] = ClickPoint(**data)
        self._commit_points()

    def _set_point_enabled(self, row, enabled):
        if self.state != State.IDLE or self.pick_overlay:
            return
        self._remember()
        self.multiclick_points[row].enabled = enabled
        self._selected_row = row
        self._commit_points()

    def add_click_point(self, x, y, button="Left", click_type="Single", interval_ms=1000,
                        enabled=True, name="", interval_min_ms=0, interval_max_ms=0,
                        jitter_px=0, hold_ms=0, action_kind="click", key_combo="",
                        wheel_delta=-1, text_value="", script_name="", save=True):
        if self.state != State.IDLE:
            return False
        try:
            data = normalize_point({
                "x": x, "y": y, "button": button, "click_type": click_type,
                "interval_ms": interval_ms, "enabled": enabled,
                "name": name or f"点位 {len(self.multiclick_points) + 1}",
                "interval_min_ms": interval_min_ms, "interval_max_ms": interval_max_ms,
                "jitter_px": jitter_px, "hold_ms": hold_ms,
                "action_kind": action_kind, "key_combo": key_combo,
                "wheel_delta": wheel_delta, "text_value": text_value, "script_name": script_name,
            }, len(self.multiclick_points) + 1)
        except ValueError as exc:
            self.set_status("无法添加点位", str(exc), error=True)
            return False
        self._remember()
        self.multiclick_points.append(ClickPoint(**data))
        self._selected_row = len(self.multiclick_points) - 1
        if save:
            self._commit_points()
        return True

    def add_non_click_action(self, action_kind: str):
        if self.state != State.IDLE or self.pick_overlay:
            return False
        defaults = {
            "key": {"name": f"按键 {len(self.multiclick_points) + 1}", "key_combo": "enter"},
            "wheel": {"name": f"滚轮 {len(self.multiclick_points) + 1}", "wheel_delta": -3},
            "text": {"name": f"输入文本 {len(self.multiclick_points) + 1}", "text_value": ""},
            "script": {"name": f"运行脚本 {len(self.multiclick_points) + 1}",
                       "script_name": self.scripts[0] if getattr(self, "scripts", None) else ""},
        }
        spec = defaults.get(action_kind)
        if not spec:
            return False
        return self.add_click_point(0, 0, action_kind=action_kind, **spec)

    def add_current_click_point(self):
        from PySide6.QtGui import QCursor
        pos = logical_to_physical(QCursor.pos())
        mapped = self._screen_to_profile_xy(pos.x(), pos.y())
        if mapped is None:
            return
        self.add_click_point(mapped[0], mapped[1])

    def reorder_click_points(self, new_order):
        if self.state != State.IDLE or self.pick_overlay:
            self._refresh_workbench_points()
            return False
        count = len(self.multiclick_points)
        if len(new_order) != count or sorted(new_order) != list(range(count)):
            self._refresh_workbench_points()
            return False
        if new_order == list(range(count)):
            return False
        self._remember()
        selected_old = self._selected_row
        self.multiclick_points = [self.multiclick_points[i] for i in new_order]
        if selected_old in new_order:
            self._selected_row = new_order.index(selected_old)
        self._commit_points()
        return True

    def set_all_points_enabled(self, enabled: bool):
        if self.state != State.IDLE or self.pick_overlay or not self.multiclick_points:
            return False
        if all(point.enabled == bool(enabled) for point in self.multiclick_points):
            return False
        self._remember()
        for point in self.multiclick_points:
            point.enabled = bool(enabled)
        self._commit_points()
        return True

    def batch_update_points(self, interval_min_ms=None, interval_max_ms=None, jitter_px=None, hold_ms=None):
        if self.state != State.IDLE or self.pick_overlay or not self.multiclick_points:
            return False
        self._remember()
        updated = []
        for idx, point in enumerate(self.multiclick_points, 1):
            raw = asdict(point)
            if interval_min_ms is not None:
                raw["interval_ms"] = int(interval_min_ms)
                raw["interval_min_ms"] = int(interval_min_ms)
            if interval_max_ms is not None:
                raw["interval_max_ms"] = max(raw["interval_min_ms"], int(interval_max_ms))
            elif interval_min_ms is not None:
                raw["interval_max_ms"] = max(raw["interval_min_ms"], raw["interval_max_ms"])
            if jitter_px is not None:
                raw["jitter_px"] = int(jitter_px)
            if hold_ms is not None:
                raw["hold_ms"] = int(hold_ms)
            updated.append(ClickPoint(**normalize_point(raw, idx)))
        self.multiclick_points = updated
        self._commit_points()
        return True

    def show_batch_edit_dialog(self):
        if self.state != State.IDLE or self.pick_overlay or not self.multiclick_points:
            return False
        dialog = QDialog(self)
        dialog.setWindowTitle("批量修改点位参数")
        dialog.setMinimumWidth(360)
        dialog.setStyleSheet(WORKBENCH_STYLE)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(12)
        layout.addWidget(label(f"将勾选的参数统一应用到当前方案全部 {len(self.multiclick_points)} 个点位。", "mutedText"))
        form = QFormLayout()
        chk_interval = QCheckBox("修改间隔 (ms)")
        chk_interval.setChecked(True)
        spin_min = QSpinBox()
        spin_max = QSpinBox()
        for spin in (spin_min, spin_max):
            spin.setRange(1, 999999)
            spin.setValue(1000)
            spin.setSuffix(" ms")
        interval_row = QWidget()
        i_layout = QHBoxLayout(interval_row)
        i_layout.setContentsMargins(0, 0, 0, 0)
        i_layout.addWidget(spin_min)
        i_layout.addWidget(label("～"))
        i_layout.addWidget(spin_max)
        chk_jitter = QCheckBox("修改随机偏移 (px)")
        spin_jitter = QSpinBox()
        spin_jitter.setRange(0, 500)
        spin_jitter.setSuffix(" px")
        chk_hold = QCheckBox("修改按下时长 (ms)")
        spin_hold = QSpinBox()
        spin_hold.setRange(0, 10000)
        spin_hold.setSuffix(" ms")
        form.addRow(chk_interval, interval_row)
        form.addRow(chk_jitter, spin_jitter)
        form.addRow(chk_hold, spin_hold)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("应用到全部")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() != QDialog.Accepted:
            return False
        low = spin_min.value() if chk_interval.isChecked() else None
        high = max(low, spin_max.value()) if low is not None else None
        return self.batch_update_points(
            interval_min_ms=low,
            interval_max_ms=high,
            jitter_px=spin_jitter.value() if chk_jitter.isChecked() else None,
            hold_ms=spin_hold.value() if chk_hold.isChecked() else None,
        )

    def move_click_point(self, delta):
        row, target = self._selected_row, self._selected_row + delta
        if self.state != State.IDLE or row < 0 or not 0 <= target < len(self.multiclick_points):
            return
        self._remember()
        self.multiclick_points[row], self.multiclick_points[target] = self.multiclick_points[target], self.multiclick_points[row]
        self._selected_row = target
        self._commit_points()

    def duplicate_click_point(self):
        if self.state != State.IDLE or self._selected_row < 0:
            return
        self._remember()
        point = replace(self.multiclick_points[self._selected_row])
        point.name += " 副本"
        self._selected_row += 1
        self.multiclick_points.insert(self._selected_row, point)
        self._commit_points()

    def delete_selected_click_point(self):
        if self.state != State.IDLE or self._selected_row < 0:
            return
        self._remember()
        self.multiclick_points.pop(self._selected_row)
        self._selected_row = min(self._selected_row, len(self.multiclick_points) - 1)
        self._commit_points()

    def _delete_shortcut(self):
        if self.pages.currentIndex() == 0 and not isinstance(QApplication.focusWidget(), (QLineEdit, QSpinBox)):
            self.delete_selected_click_point()

    def undo_multiclick_edit(self):
        if self.state != State.IDLE or self.pick_overlay or not self._history:
            return
        profile = self._history.pop()
        self.multiclick_profiles[self.active_profile_name] = profile
        self.multiclick_points = [ClickPoint(**point) for point in profile["points"]]
        self._selected_row = min(max(0, self._selected_row), len(self.multiclick_points) - 1)
        self._save_profiles()
        self._refresh_all(reset_status=True)

    def new_multiclick_profile(self):
        if self.state != State.IDLE:
            return
        name, accepted = QInputDialog.getText(self, "新建方案", "方案名称：")
        name = name.strip()
        if not accepted or not name:
            return
        if name in self.multiclick_profiles:
            self.set_status("方案名称已存在", "请使用另一个名称。", error=True)
            return
        self.multiclick_profiles[name] = normalize_profile({})
        self._refresh_profile_list()
        self.load_selected_multiclick_profile(name)

    def duplicate_current_multiclick_profile(self):
        if self.state != State.IDLE or self.pick_overlay:
            return None
        if not self.save_current_multiclick_profile():
            return None
        with self._state_lock:
            new_name = self.store.duplicate_current()
        self.multiclick_points = [ClickPoint(**point) for point in self.current_multiclick_profile()["points"]]
        self._selected_row = 0 if self.multiclick_points else -1
        self._save_profiles()
        self._refresh_all(reset_status=True)
        self.set_status("已复制方案", new_name)
        return new_name

    def rename_multiclick_profile(self):
        old = self.active_profile_name
        name, accepted = QInputDialog.getText(self, "重命名方案", "方案名称：", text=old)
        name = name.strip()
        if not accepted or not name or name == old or self.state != State.IDLE:
            return
        if name in self.multiclick_profiles:
            self.set_status("方案名称已存在", "请使用另一个名称。", error=True)
            return
        with self._state_lock:
            self.store.rename_current(name)
        self._save_profiles()
        self._refresh_profile_list()
        if self.scene_rules_dialog and self.scene_rules_dialog.isVisible():
            self.scene_rules_dialog.reload_from_owner()

    def delete_current_multiclick_profile(self):
        if self.state != State.IDLE:
            return
        answer = QMessageBox.question(self, "删除方案", f"删除“{self.active_profile_name}”及其点位？",
                                      QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer != QMessageBox.Yes:
            return
        with self._state_lock:
            self.store.delete_current()
        self.multiclick_points = [ClickPoint(**point) for point in self.current_multiclick_profile()["points"]]
        self._selected_row = 0 if self.multiclick_points else -1
        self._save_profiles()
        self._refresh_all(reset_status=True)
        if self.scene_rules_dialog and self.scene_rules_dialog.isVisible():
            self.scene_rules_dialog.reload_from_owner()

    def import_multiclick_profile(self, path=None):
        if self.state != State.IDLE:
            return False
        if not isinstance(path, (str, Path)):
            path, _ = QFileDialog.getOpenFileName(self, "导入方案", "", "方案文件 (*.json *.json5)")
        if not path:
            return False
        try:
            with open(path, encoding="utf-8-sig") as file:
                data = json5.load(file)
            if not isinstance(data, dict):
                raise ValueError("方案文件需要是一个对象")
            profile = normalize_profile(data.get("profile", data))
            used_hotkeys = set(self._hotkeys.values()) | {
                p.get("switch_hotkey", "") for p in self.multiclick_profiles.values() if p.get("switch_hotkey")
            }
            if profile.get("switch_hotkey") in used_hotkeys:
                profile["switch_hotkey"] = ""
            base = data.get("name", Path(path).stem)
            if not isinstance(base, str) or not base.strip():
                raise ValueError("方案名称不能为空")
            name = self.store.unique_name(base.strip())
        except (OSError, ValueError, TypeError) as exc:
            self.append_log(f"导入方案失败：{exc}")
            self.set_status("导入方案失败", str(exc), error=True)
            return False
        with self._state_lock:
            self.multiclick_profiles[name] = profile
        self._refresh_profile_list()
        self.load_selected_multiclick_profile(name)
        self.set_status("方案已导入", name)
        return True

    def export_multiclick_profile(self, path=None):
        if not self.save_current_multiclick_profile():
            return False
        if not isinstance(path, (str, Path)):
            path, _ = QFileDialog.getSaveFileName(self, "导出方案", f"{self.active_profile_name}.json5", "方案文件 (*.json *.json5)")
        if not path:
            return False
        try:
            with open(path, "w", encoding="utf-8") as file:
                json5.dump({"name": self.active_profile_name, "profile": self.make_multiclick_profile()},
                           file, ensure_ascii=False, indent=2)
        except (OSError, ValueError) as exc:
            self.set_status("导出方案失败", str(exc), error=True)
            self.append_log(f"导出方案失败：{exc}")
            return False
        self.set_status("方案已导出", str(path))
        return True

    def _refresh_run_options(self):
        self._populating = True
        profile = self.current_multiclick_profile()
        self.choice_multiclick_mode.setCurrentIndex(self.choice_multiclick_mode.findData(profile["mode"]))
        limits = [(key, profile[key]) for key in ("max_rounds", "max_clicks", "max_duration") if profile[key]]
        kind = {"max_rounds": "rounds", "max_clicks": "clicks", "max_duration": "duration"}
        key = kind[limits[0][0]] if len(limits) == 1 else "custom" if limits else "none"
        self.choice_run_limit.setCurrentIndex(self.choice_run_limit.findData(key))
        self.spin_run_limit.setVisible(key not in ("none", "custom"))
        self.spin_run_limit.setMaximum(86400 if key == "duration" else 9999999)
        self.spin_run_limit.setSuffix({"rounds": " 轮", "clicks": " 次", "duration": " 秒"}.get(key, ""))
        if limits:
            self.spin_run_limit.setValue(limits[0][1])
        coord_mode = profile.get("coord_mode", "screen")
        self.choice_coord_mode.setCurrentIndex(max(0, self.choice_coord_mode.findData(coord_mode)))
        self.window_bind_bar.setVisible(coord_mode != "screen")
        title = profile.get("target_title", "")
        proc = profile.get("target_process", "")
        ref_w, ref_h = int(profile.get("ref_width", 0) or 0), int(profile.get("ref_height", 0) or 0)
        if title or proc:
            desc = title or proc
            if title and proc:
                desc = f"{title} ({proc})"
            if coord_mode == "window_ratio" and ref_w and ref_h:
                desc += f" · 基准 {ref_w}×{ref_h}"
            self.window_bind_label.setText(desc)
            self.window_bind_label.setToolTip(desc)
        else:
            self.window_bind_label.setText("未绑定目标窗口（请点击右侧拾取）")
            self.window_bind_label.setToolTip("")
        for control, profile_key in ((self.spin_countdown, "countdown"), (self.spin_max_duration, "max_duration"),
                                     (self.spin_max_clicks, "max_clicks"), (self.spin_max_rounds, "max_rounds")):
            control.setValue(profile[profile_key])
        self.check_corner_stop.setChecked(profile["corner_stop"])
        self.check_auto_switch.setChecked(self.store.auto_switch)
        enabled_rules = sum(1 for rule in self.store.rules if rule.get("enabled", True))
        self.bt_scene_rules.setText(
            f"变量与切换规则 ({enabled_rules})" if enabled_rules else "变量与切换规则"
        )
        self._populating = False

    def current_coord_mapper(self, profile_name=None) -> CoordinateMapper:
        name = profile_name or self.active_profile_name
        profile = self.multiclick_profiles.get(name, self.current_multiclick_profile())
        return CoordinateMapper.from_profile(profile, hwnd_hint=self._bound_hwnds.get(name))

    def _screen_to_profile_xy(self, screen_x: int, screen_y: int):
        mapper = self.current_coord_mapper()
        if not mapper.requires_window:
            return int(screen_x), int(screen_y)
        mapped = mapper.to_profile(screen_x, screen_y)
        if mapped is None:
            self.set_status("未定位到目标窗口", "请先点击“拾取目标窗口”，或确保目标窗口未最小化。", error=True)
            return None
        return mapped

    def _change_coord_mode(self, *args):
        if self._populating or self.state != State.IDLE:
            return
        mode = self.choice_coord_mode.currentData() or "screen"
        profile = self.current_multiclick_profile()
        if profile.get("coord_mode", "screen") == mode:
            return
        self._remember()
        profile["coord_mode"] = mode
        self._save_profiles()
        self._refresh_all(reset_status=True)

    def bind_target_window(self, info: dict):
        if not info or self.state != State.IDLE:
            return False
        profile = self.current_multiclick_profile()
        self._remember()
        profile["target_title"] = (info.get("title") or "").strip()
        profile["target_process"] = (info.get("process") or "").strip()
        rect = info.get("rect")
        if rect and len(rect) == 4:
            profile["ref_width"] = int(rect[2])
            profile["ref_height"] = int(rect[3])
        if info.get("hwnd"):
            self._bound_hwnds[self.active_profile_name] = int(info["hwnd"])
        if profile.get("coord_mode", "screen") == "screen":
            profile["coord_mode"] = "window"
        self._save_profiles()
        self._refresh_all(reset_status=True)
        label_text = profile["target_title"] or profile["target_process"]
        self.set_status("已绑定目标窗口", label_text)
        self.append_log(f"方案「{self.active_profile_name}」已绑定目标窗口：{label_text}")
        return True

    def pick_target_window(self):
        if self.state != State.IDLE or self.pick_overlay:
            return
        self._picking_restore_float = bool(self.floating_control and self.floating_control.isVisible())
        self.pick_overlay = PickWindowOverlay()
        self.pick_overlay.windowPicked.connect(self.bind_target_window)
        self.pick_overlay.finished.connect(self._finish_pick)
        self.pick_overlay.show()
        self.pick_overlay.raise_()
        self.pick_overlay.activateWindow()
        self.hide()
        if self.floating_control:
            self.floating_control.hide()
        self._update_controls()

    def _toggle_auto_switch(self, checked):
        if self._populating or self.state != State.IDLE:
            return
        with self._state_lock:
            self.store.auto_switch = bool(checked)
        self._save_profiles()
        self._refresh_sidebar_scene_card()
        self._refresh_run_options()
        self._update_controls()
        self._show_ready_status()

    def show_scene_rules(self):
        if self.pick_overlay:
            return
        if self.scene_rules_dialog is None:
            self.scene_rules_dialog = SceneRulesDialog(self)
        self.scene_rules_dialog.reload_from_owner()
        self.scene_rules_dialog.show()
        self.scene_rules_dialog.raise_()
        self.scene_rules_dialog.activateWindow()

    def apply_scene_config(self, variables, rules, auto_switch, pause_when_unmatched,
                           profile_hotkeys=None, variable_presets=None, variable_hotkeys=None):
        with self._state_lock:
            self.store.variables = normalize_variables(variables)
            if variable_presets is not None:
                self.store.variable_presets = {
                    k: v for k, v in normalize_variable_presets(variable_presets).items()
                    if k in self.store.variables
                }
            else:
                self.store.variable_presets = {
                    k: v for k, v in self.store.variable_presets.items() if k in self.store.variables
                }
            if variable_hotkeys is not None:
                self.store.variable_hotkeys = {
                    k: v for k, v in normalize_variable_hotkeys(variable_hotkeys).items()
                    if k in self.store.variables
                }
            else:
                self.store.variable_hotkeys = {
                    k: v for k, v in self.store.variable_hotkeys.items() if k in self.store.variables
                }
            self.store.rules = normalize_rules(rules)
            self.store.auto_switch = bool(auto_switch)
            self.store.pause_when_unmatched = bool(pause_when_unmatched)
            if profile_hotkeys:
                for name, hotkey in profile_hotkeys.items():
                    if name in self.store.profiles:
                        self.store.profiles[name]["switch_hotkey"] = hotkey
        self._save_profiles()
        self._refresh_profile_list()
        self._refresh_sidebar_scene_card()
        self._refresh_run_options()
        self._update_controls()
        if self.state == State.IDLE:
            self._show_ready_status()
        elif self.multiclick_thread:
            self.multiclick_thread._wake.set()

    def set_scene_variable(self, name: str, value: str):
        key = str(name).strip()
        if not key:
            raise ValueError("变量名不能为空")
        with self._state_lock:
            self.store.variables[key] = str(value)
        self._save_profiles()
        self._refresh_sidebar_scene_card()
        if self.floating_control:
            self.floating_control.sync()
        if self.scene_rules_dialog and self.scene_rules_dialog.isVisible():
            self.scene_rules_dialog.reload_from_owner()
        if self.multiclick_thread:
            self.multiclick_thread._wake.set()

    def cycle_scene_variable(self, name: str):
        with self._state_lock:
            next_val = self.store.cycle_variable(name)
        if next_val is None:
            return None
        self._save_profiles()
        self._refresh_sidebar_scene_card()
        if self.floating_control:
            self.floating_control.sync()
        if self.scene_rules_dialog and self.scene_rules_dialog.isVisible():
            self.scene_rules_dialog.reload_from_owner()
        self.append_log(f"快捷键切换变量「{name}」→ {next_val}")
        if self.state == State.IDLE:
            self.set_status(f"变量已切换 · {name}", next_val)
        if self.multiclick_thread:
            self.multiclick_thread._wake.set()
        return next_val

    def _has_enabled_rules(self):
        return any(rule.get("enabled", True) and rule.get("target_profile") in self.store.profiles
                   for rule in self.store.rules)

    def _has_runnable_points(self):
        if any(point.enabled for point in self.multiclick_points):
            return True
        if self.store.auto_switch:
            for rule in self.store.rules:
                if not rule.get("enabled", True):
                    continue
                target = self.store.profiles.get(rule.get("target_profile"))
                if target and any(p.get("enabled", True) for p in target.get("points", [])):
                    return True
        return False

    def resolve_active_run_plan(self):
        with self._state_lock:
            if not self.store.auto_switch or not self.store.rules:
                return None
            variables = copy.deepcopy(self.store.variables)
            rules = copy.deepcopy(self.store.rules)
            profiles = copy.deepcopy(self.store.profiles)
            bound_hwnds = dict(self._bound_hwnds)
        sampler = self.environment_sampler or sample_environment
        snapshot = sampler(variables)
        match = resolve_scene(rules, snapshot, profiles)
        if match is None:
            return None
        target = profiles.get(match.target_profile)
        if not target:
            return None
        return ResolvedRunPlan(
            profile_name=match.target_profile,
            rule_name=match.rule_name,
            points=[ClickPoint(**point) for point in target["points"]],
            mode=target["mode"],
            interval_scale=match.interval_scale,
            offset_x=match.offset_x,
            offset_y=match.offset_y,
            coord_mapper=CoordinateMapper.from_profile(target, hwnd_hint=bound_hwnds.get(match.target_profile)),
        )

    @Slot(str, str)
    def on_multiclick_profile_switched(self, profile_name, rule_name):
        self.running_profile_name = profile_name
        self.running_rule_name = rule_name
        self.on_multiclick_active_point(-1)
        self.set_status("正在运行", f"规则「{rule_name}」→ 方案「{profile_name}」")
        if self.floating_control:
            self.floating_control.sync()

    @Slot(int)
    def on_multiclick_active_point(self, row_index):
        self._running_active_row = int(row_index)
        same_profile = not self.running_profile_name or self.running_profile_name == self.active_profile_name
        for index in range(self.point_list_widget.count()):
            widget = self.point_list_widget.itemWidget(self.point_list_widget.item(index))
            if widget:
                widget.set_running_active(same_profile and index == self._running_active_row)

    def _change_mode(self, *args):
        if self.state != State.IDLE:
            return
        self._remember()
        self.current_multiclick_profile()["mode"] = self.choice_multiclick_mode.currentData()
        self._save_profiles()
        self._update_controls()

    def _change_limit_type(self, *args):
        if self.state != State.IDLE:
            return
        kind = self.choice_run_limit.currentData()
        if kind == "custom":
            self.show_run_settings()
            self._refresh_run_options()
            return
        self._remember()
        profile = self.current_multiclick_profile()
        for key in ("max_rounds", "max_clicks", "max_duration"):
            profile[key] = 0
        key = {"rounds": "max_rounds", "clicks": "max_clicks", "duration": "max_duration"}.get(kind)
        if key:
            profile[key] = 20 if kind == "rounds" else 100 if kind == "clicks" else 60
        self._save_profiles()
        self._refresh_run_options()
        self._show_ready_status()

    def _change_limit_value(self):
        if self._populating or self.state != State.IDLE:
            return
        key = {"rounds": "max_rounds", "clicks": "max_clicks", "duration": "max_duration"}.get(self.choice_run_limit.currentData())
        if key and self.current_multiclick_profile()[key] != self.spin_run_limit.value():
            self._remember()
            self.current_multiclick_profile()[key] = self.spin_run_limit.value()
            self._save_profiles()
            self._refresh_run_options()

    def _apply_run_settings(self):
        if self._populating or self.state != State.IDLE:
            return
        profile = self.current_multiclick_profile()
        edited = {"countdown": self.spin_countdown.value(), "max_duration": self.spin_max_duration.value(),
                  "max_clicks": self.spin_max_clicks.value(), "max_rounds": self.spin_max_rounds.value(),
                  "corner_stop": self.check_corner_stop.isChecked()}
        if all(profile[key] == value for key, value in edited.items()):
            return
        self._remember()
        profile.update(edited)
        self._save_profiles()
        self._refresh_run_options()
        self._show_ready_status()

    def show_run_settings(self):
        if self.state != State.IDLE:
            return
        self._refresh_run_options()
        self.settings_dialog.show()
        self.settings_dialog.raise_()
        self.settings_dialog.activateWindow()

    def pick_click_point(self):
        self._start_pick(False)

    def start_stream_pick_points(self):
        self._start_pick(True)

    def repick_click_point(self):
        if self._selected_row >= 0:
            self._start_pick(False, self._selected_row)

    def _start_pick(self, stream, replace_row=None):
        if self.state != State.IDLE or self.pick_overlay:
            return
        self._picking_restore_float = bool(self.floating_control and self.floating_control.isVisible())
        message = "连续采点：单击添加位置 · Esc 结束" if stream else "单击选择目标位置 · Esc 取消"
        self.pick_overlay = PickPointOverlay(stream_mode=stream, message=message)
        self.pick_overlay.pointPicked.connect(
            lambda x, y: self._picked_point(x, y, replace_row))
        self.pick_overlay.finished.connect(self._finish_pick)
        self.pick_overlay.show()
        self.pick_overlay.raise_()
        self.pick_overlay.activateWindow()
        self.hide()
        if self.floating_control:
            self.floating_control.hide()
        self._update_controls()

    def _picked_point(self, x, y, replace_row):
        mapped = self._screen_to_profile_xy(x, y)
        if mapped is None:
            return
        px, py = mapped
        if replace_row is not None and replace_row < len(self.multiclick_points):
            self._remember()
            self.multiclick_points[replace_row].x = px
            self.multiclick_points[replace_row].y = py
            self._selected_row = replace_row
            self._commit_points()
        else:
            self.add_click_point(px, py)

    def _finish_pick(self):
        overlay = self.pick_overlay
        self.pick_overlay = None
        if overlay:
            overlay.deleteLater()
        if not self.closing:
            if self._picking_restore_float:
                self.floating_control.show()
                self.floating_control.raise_()
            else:
                self.show()
                self.raise_()
                self.activateWindow()
        self._update_controls()

    def show_point_markers(self):
        if not self.multiclick_points:
            self.set_status("等待添加点位", "添加点位后即可预览屏幕标记。")
            return
        if self.marker_overlay:
            self.marker_overlay.close()
            self.marker_overlay.deleteLater()
        self.marker_overlay = PointMarkerOverlay(self.collect_multiclick_points(), self.current_coord_mapper())
        self.marker_overlay.show()
        QTimer.singleShot(2500, self._close_point_markers)

    def _close_point_markers(self):
        if self.marker_overlay:
            self.marker_overlay.close()
            self.marker_overlay.deleteLater()
            self.marker_overlay = None

    def test_selected_click_point(self):
        self.test_click_point_by_row(self._selected_row)

    def test_click_point_by_row(self, row):
        if self.state != State.IDLE or self.pick_overlay:
            return False
        if not 0 <= row < len(self.multiclick_points):
            self.set_status("请先选择一个点位")
            return False
        self._select_workbench_point(row)
        point = self.multiclick_points[row]
        try:
            self.execute_single_click(point)
        except Exception as exc:
            logger.exception("Point test failed")
            self.set_status("点位测试失败", str(exc), error=True)
            self.append_log(f"点位测试失败 · {point.name}：{exc}")
            return False
        action_desc = describe_point_action(point)
        detail = f"坐标 {point.x}, {point.y}" if (getattr(point, "action_kind", "click") or "click") in ("click", "wheel") else action_desc
        self.set_status(f"测试完成 · {point.name}", detail)
        self.append_log(f"点位测试完成 · {point.name} · {action_desc}")
        return True

    def execute_single_click(self, point):
        return execute_click(
            point,
            coord_mapper=self.current_coord_mapper(),
            scripts_dir=self.data_dir / "scripts",
        )

    def toggle_multiclick_start(self):
        if self.state == State.IDLE:
            self.start_multiclick()
        elif self.state == State.MULTI_RUNNING:
            self.pause_multiclick()

    def start_multiclick(self):
        if self.state != State.IDLE or self.pick_overlay or self.multiclick_thread:
            return
        self._apply_inspector_edits()
        use_rules = self.store.auto_switch and self._has_enabled_rules()
        if not self._has_runnable_points():
            self.set_status("没有启用的点位", "启用至少一个点位，或配置有效的切换规则后即可开始。")
            return
        if not self.save_current_multiclick_profile():
            return
        profile = self.current_multiclick_profile()
        self.multiclick_stopping = False
        self.running_profile_name = self.active_profile_name
        self.running_rule_name = ""
        self._running_active_row = -1
        self.multiclick_thread = MultiClickClass(
            self, self.collect_multiclick_points(), mode=profile["mode"],
            countdown_seconds=profile["countdown"], max_duration_seconds=profile["max_duration"],
            max_clicks=profile["max_clicks"], max_rounds=profile["max_rounds"], corner_stop=profile["corner_stop"],
            active_profile_name=self.active_profile_name,
            profile_resolver=self.resolve_active_run_plan if use_rules else None,
            pause_when_unmatched=self.store.pause_when_unmatched if use_rules else False,
            coord_mapper=self.current_coord_mapper(),
            scripts_dir=self.data_dir / "scripts")
        self.multiclick_thread.finished.connect(self.handle_multiclick_status)
        self._last_point_label = "等待开始"
        self.update_state(State.MULTI_RUNNING)
        detail = f"按规则自动切换 · 默认 {self.active_profile_name}" if use_rules else f"即将执行 {self.active_profile_name}"
        self.set_status("准备开始", detail)
        self.multiclick_thread.start()

    def pause_multiclick(self):
        if not self.multiclick_thread or self.multiclick_stopping:
            return
        self.multiclick_thread.toggle_pause()
        self.set_status("已暂停" if self.multiclick_thread.pause_flag else "正在运行")
        self._update_controls()

    def stop_multiclick(self):
        if self.multiclick_thread:
            self.multiclick_stopping = True
            self.multiclick_thread.stop()
            self.set_status("正在停止…")
            self._update_controls()

    @Slot()
    def handle_multiclick_status(self):
        thread = self.multiclick_thread
        if thread is None:
            return
        self.multiclick_thread = None
        self.multiclick_stopping = False
        self.running_profile_name = ""
        self.running_rule_name = ""
        self.on_multiclick_active_point(-1)
        self.update_state(State.IDLE)
        self._close_point_markers()
        self.set_status(thread.message,
                        f"已执行 {thread.click_count} 次 · 运行 {int(thread.active_elapsed())} 秒" +
                        (f" · {thread.error_message}" if thread.error_message else ""),
                        error=thread.outcome == "failed")
        thread.deleteLater()

    @Slot(int, int, str)
    def update_multiclick_runtime(self, clicks, elapsed, point_label):
        self._last_point_label = point_label
        if self.multiclick_thread and not self.multiclick_stopping:
            if self.multiclick_thread.pause_flag:
                title = "已暂停"
            elif self.multiclick_thread.rule_waiting:
                title = "等待规则匹配…"
            elif self.multiclick_thread.window_waiting:
                title = "等待目标窗口…"
            else:
                title = "正在运行"
            rounds = clicks // max(1, len(self.multiclick_thread.points))
            self.set_status(title, f"已执行 {clicks} 次 · {rounds} 轮 · {elapsed} 秒 · {point_label}")

    @Slot(int)
    def show_multiclick_countdown(self, seconds_left):
        if self.multiclick_thread and not self.multiclick_stopping:
            self.set_status(f"{seconds_left} 秒后开始", f"即将执行 {self.active_profile_name}")

    def _tick_runtime(self):
        thread = self.multiclick_thread
        if thread and thread.started_at is not None and not self.multiclick_stopping:
            self.update_multiclick_runtime(thread.click_count, int(thread.active_elapsed()), self._last_point_label)

    def _show_ready_status(self):
        if self.state != State.IDLE:
            return
        count = sum(point.enabled for point in self.multiclick_points)
        if self.store.auto_switch and self._has_enabled_rules():
            rule_count = sum(1 for r in self.store.rules if r.get("enabled", True))
            self.set_status("准备就绪 · 自动切换",
                            f"{rule_count} 条启用规则 · 启动前倒计时 {self.current_multiclick_profile()['countdown']} 秒")
        elif self.store.auto_switch and not self._has_enabled_rules():
            self.set_status("按规则切换已开启", "请在左侧“变量与切换规则”中添加至少一条有效规则")
        elif not self.multiclick_points:
            self.set_status("等待添加点位", "添加并启用一个点位后即可开始")
        elif not count:
            self.set_status("没有启用的点位", "启用至少一个点位后即可开始")
        else:
            self.set_status("准备就绪", f"{count} 个已启用点位 · 启动前倒计时 {self.current_multiclick_profile()['countdown']} 秒")

    @Slot(str)
    def set_status(self, title, detail=None, error=False):
        self.runtime_title.setText(title)
        if detail is not None:
            self.runtime_detail.setText(detail)
            self.runtime_detail.setToolTip(detail)
        if error:
            status_state, glyph, dot_color = "error", "▲", "#C62828"
        elif self.state == State.MULTI_RUNNING and self.multiclick_thread and (
            self.multiclick_thread.pause_flag
            or self.multiclick_thread.rule_waiting
            or self.multiclick_thread.window_waiting
        ):
            status_state, glyph, dot_color = "paused", "⏸", "#9A5700"
        elif self.state in (State.MULTI_RUNNING, State.RUNNING, State.RECORDING):
            status_state, glyph, dot_color = "running", "▶", "#146C38"
        else:
            status_state, glyph, dot_color = "ready", "●", "#0066CC"
        self.runtime_dot.setText(glyph)
        self.runtime_dot.setStyleSheet(f"color:{dot_color}; background: transparent;")
        if hasattr(self, "status_capsule") and self.status_capsule.property("statusState") != status_state:
            self.status_capsule.setProperty("statusState", status_state)
            self.status_capsule.style().unpolish(self.status_capsule)
            self.status_capsule.style().polish(self.status_capsule)
            self.status_capsule.update()
        self.runtime_title.setToolTip(title)
        if hasattr(self, "script_status_label") and self.pages.currentIndex() == 1:
            self.script_status_label.setText(title)
        if self.floating_control:
            self.floating_control.sync()

    @Slot(str)
    def append_log(self, message):
        timestamp = datetime.datetime.now().strftime("%H:%M:%S")
        text = f"{timestamp}  {message}"
        self._logs.append(text)
        self._logs = self._logs[-2000:]
        self.textlog.appendPlainText(text)
        if hasattr(self, "log_view"):
            self.log_view.appendPlainText(text)

    def show_multiclick_log(self):
        if not hasattr(self, "log_dialog"):
            self.log_dialog = QDialog(self)
            self.log_dialog.setWindowTitle("运行记录")
            self.log_dialog.resize(700, 420)
            layout = QVBoxLayout(self.log_dialog)
            self.log_view = QPlainTextEdit()
            self.log_view.setReadOnly(True)
            self.log_view.document().setMaximumBlockCount(2000)
            layout.addWidget(self.log_view)
            close = button("关闭")
            close.clicked.connect(self.log_dialog.close)
            layout.addWidget(close, 0, Qt.AlignRight)
        self.log_view.setPlainText("\n".join(self._logs))
        self.log_dialog.show()
        self.log_dialog.raise_()
        self.log_dialog.activateWindow()

    def update_state(self, state):
        self.state = state
        self.updateStateSignal.emit(state)
        self._update_controls()

    def _update_controls(self):
        locked = self.state != State.IDLE or bool(self.pick_overlay)
        has_point = 0 <= self._selected_row < len(self.multiclick_points)
        for control in (self.bt_profile_new, self.profile_list_widget, self.bt_profile_more,
                        self.bt_profile_import, self.bt_workbench_export, self.bt_multiclick_pick,
                        self.bt_empty_add, self.bt_point_more, self.choice_multiclick_mode,
                        self.choice_run_limit, self.spin_run_limit, self.choice_coord_mode,
                        self.bt_pick_window, self.check_auto_switch,
                        self.bt_settings, self.bt_run_options):
            control.setEnabled(not locked)
        self.point_list_widget.setDragEnabled(not locked)
        for control in (self.edit_point_name, self.choice_point_action_kind, self.spin_point_x,
                        self.spin_point_y, self.bt_repick_point, self.spin_point_min,
                        self.spin_point_max, self.spin_point_jitter, self.spin_point_hold,
                        self.choice_point_button, self.choice_point_type, self.edit_point_key,
                        self.choice_wheel_dir, self.spin_wheel_steps, self.edit_point_text,
                        self.choice_point_script, self.bt_inspector_test, self.bt_point_copy,
                        self.bt_point_delete):
            control.setEnabled(has_point and not locked)
        self.bt_scene_rules.setEnabled(not self.pick_overlay and self.state in (State.IDLE, State.MULTI_RUNNING))
        self.side_var_key.setEnabled(not self.pick_overlay and self.state in (State.IDLE, State.MULTI_RUNNING))
        self.side_var_val.setEnabled(not self.pick_overlay and self.state in (State.IDLE, State.MULTI_RUNNING))
        self.bt_point_up.setEnabled(has_point and self._selected_row > 0 and not locked)
        self.bt_point_down.setEnabled(has_point and self._selected_row < len(self.multiclick_points) - 1 and not locked)
        self.bt_multiclick_mark.setEnabled(bool(self.multiclick_points) and not locked)
        self.bt_undo.setEnabled(bool(self._history) and not locked)
        for index in range(self.point_list_widget.count()):
            row = self.point_list_widget.itemWidget(self.point_list_widget.item(index))
            row.set_locked(locked)
        enabled = self._has_runnable_points()
        running = self.state == State.MULTI_RUNNING
        paused = running and self.multiclick_thread and self.multiclick_thread.pause_flag
        self.bt_multiclick_start.setText(
            f"继续运行  {self.multiclick_start_hotkey.upper()}" if paused else
            f"暂停任务  {self.multiclick_start_hotkey.upper()}" if running else
            f"开始运行  {self.multiclick_start_hotkey.upper()}")
        self.bt_multiclick_start.setIcon(icon("pause" if running and not paused else "play", "#ffffff"))
        self.bt_multiclick_start.setEnabled(enabled and self.state in (State.IDLE, State.MULTI_RUNNING)
                                             and not self.pick_overlay and not self.multiclick_stopping)
        self.bt_multiclick_stop.setText("正在停止…" if self.multiclick_stopping else f"停止  {self.multiclick_stop_hotkey.upper()}")
        self.bt_multiclick_stop.setEnabled(running and not self.multiclick_stopping)
        for control in (self.spin_countdown, self.spin_max_duration, self.spin_max_clicks,
                        self.spin_max_rounds, self.check_corner_stop, *self.hotkey_buttons.values()):
            control.setEnabled(not locked or self.state == State.SETTING_HOT_KEYS)
        self.bt_workbench_float.setEnabled(self.state in (State.IDLE, State.MULTI_RUNNING))
        if hasattr(self, "btrun"):
            script_running = self.state in (State.RUNNING, State.PAUSE_RUNNING)
            recording = self.state in (State.RECORDING, State.PAUSE_RECORDING)
            self.btrun.setEnabled(self.state == State.IDLE or script_running)
            self.btrun.setText("继续脚本" if self.state == State.PAUSE_RUNNING else "暂停脚本" if script_running
                              else f"运行脚本  {self._hotkeys['script_start'].upper()}")
            self.btrecord.setEnabled(self.state == State.IDLE or recording)
            self.btrecord.setText("完成录制" if recording else f"开始录制  {self._hotkeys['record'].upper()}")
            self.btpauserecord.setEnabled(recording)
            self.btpauserecord.setText("继续录制" if self.state == State.PAUSE_RECORDING else "暂停录制")
            self.bt_script_stop.setEnabled(script_running or recording)
            self.bt_script_stop.setText(f"停止  {self._hotkeys['script_stop'].upper()}")
            for control in (self.choice_script, self.stimes, self.mouse_move_interval_ms,
                            self.bt_open_script_files, self.bt_refresh_scripts):
                control.setEnabled(not locked)
        self.bt_multiclick_pick.setText(f"添加点位  {self.multiclick_pick_hotkey.upper()}")
        if self.floating_control:
            self.floating_control.sync()

    def toggle_float_panel(self):
        if self.floating_control and self.floating_control.isVisible():
            self.restore_workbench()
            return
        if self.floating_control is None:
            self.floating_control = FloatingControlWindow(self)
            screen = QApplication.primaryScreen().availableGeometry()
            self.floating_control.move(screen.center().x() - 412, screen.top() + 30)
        self.floating_control.sync()
        self.floating_control.show()
        self.floating_control.raise_()
        self.hide()

    def restore_workbench(self):
        self.show()
        self.raise_()
        self.activateWindow()
        if self.floating_control:
            self.floating_control.hide()

    def show_page(self, index):
        self.pages.setCurrentIndex(index)
        self.breadcrumb_label.setText("脚本录制与运行" if index else "自动点击")
        self.bt_workbench_export.setVisible(index == 0)
        self.bt_workbench_float.setVisible(index == 0)
        if hasattr(self, "bt_toggle_sidebar"):
            self.bt_toggle_sidebar.setVisible(index == 0)
            self.bt_toggle_inspector.setVisible(index == 0)
            self.bt_profile_more.setVisible(index == 0)

    def _auto_check_update_enabled(self) -> bool:
        raw = self.config.value("Config/AutoCheckUpdate", True)
        if isinstance(raw, bool):
            return raw
        return str(raw).strip().lower() not in ("false", "0", "no", "off")

    def _toggle_auto_update(self, checked):
        self.config.setValue("Config/AutoCheckUpdate", bool(checked))
        self.config.sync()

    def check_for_updates(self, manual: bool = False):
        if self._update_thread and self._update_thread.isRunning():
            return False
        self._manual_update_check = bool(manual)
        if manual and hasattr(self, "bt_check_update"):
            self.bt_check_update.setEnabled(False)
            self.bt_check_update.setText("正在检查…")
            self.update_status_label.setText("正在连接 GitHub 检查最新版本…")
        api_url = str(self.config.value("Config/UpdateCheckUrl", "") or "").strip() or LATEST_RELEASE_API
        self._update_thread = UpdateCheckThread(api_url=api_url, current_version=APP_VERSION, parent=self)
        self._update_thread.checked.connect(self._on_update_checked)
        self._update_thread.start()
        return True

    @Slot(object, str)
    def _on_update_checked(self, info, error):
        manual = self._manual_update_check
        self._manual_update_check = False
        thread = self._update_thread
        self._update_thread = None
        if thread:
            thread.deleteLater()
        if hasattr(self, "bt_check_update"):
            self.bt_check_update.setEnabled(True)
            self.bt_check_update.setText(f"检查更新 (v{APP_VERSION})")

        if error:
            if manual:
                self.update_status_label.setText(error)
                QMessageBox.information(self, "检查更新", error)
            return

        if info and is_newer_version(info.version, APP_VERSION):
            self._pending_update = info
            ignored = str(self.config.value("Config/IgnoredUpdateVersion", "") or "").strip()
            if manual or ignored != info.version:
                self.bt_update_notice.setText(f"发现新版本 {info.tag_name}")
                self.bt_update_notice.show()
                self.append_log(f"发现新版本 {info.tag_name}（当前 v{APP_VERSION}），可点击顶栏查看并下载")
            if hasattr(self, "update_status_label"):
                self.update_status_label.setText(f"发现新版本：{info.tag_name}（当前 v{APP_VERSION}）")
            if manual:
                self.show_update_dialog()
        else:
            self.bt_update_notice.hide()
            if manual:
                msg = f"当前已是最新版本（v{APP_VERSION}）。"
                self.update_status_label.setText(msg)
                QMessageBox.information(self, "检查更新", msg)

    def show_update_dialog(self):
        info: UpdateInfo = self._pending_update
        if not info:
            self.check_for_updates(manual=True)
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(f"发现新版本 {info.tag_name}")
        dialog.setMinimumSize(460, 320)
        dialog.setStyleSheet(WORKBENCH_STYLE)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)
        layout.addWidget(label(f"点巡 {info.tag_name} 已发布（当前版本 v{APP_VERSION}）", "inspectorTitle"))
        notes_view = QPlainTextEdit()
        notes_view.setReadOnly(True)
        notes_view.setPlainText(info.notes or "查看 Release 页面了解本次更新详情。")
        layout.addWidget(notes_view, 1)
        row = QHBoxLayout()
        bt_ignore = button("忽略此版本")
        bt_later = button("稍后再说")
        bt_download = button("前往下载", "up", "primaryButton")
        row.addWidget(bt_ignore)
        row.addStretch()
        row.addWidget(bt_later)
        row.addWidget(bt_download)
        layout.addLayout(row)

        def on_download():
            QDesktopServices.openUrl(QUrl(info.download_url or info.release_url or RELEASES_PAGE_URL))
            dialog.accept()

        def on_ignore():
            self.config.setValue("Config/IgnoredUpdateVersion", info.version)
            self.config.sync()
            self.bt_update_notice.hide()
            dialog.accept()

        bt_download.clicked.connect(on_download)
        bt_ignore.clicked.connect(on_ignore)
        bt_later.clicked.connect(dialog.reject)
        dialog.exec()

    def show_help(self):
        QMessageBox.information(self, f"使用说明 · 点巡 v{APP_VERSION}",
            f"点巡 v{APP_VERSION} — 自动点击与场景编排工作台\n\n"
            "1. 添加点位：点击后在屏幕上选位置；连续采点按 Esc 结束；右侧可切换鼠标/键盘/滚轮/文本/脚本动作。\n"
            "2. 拖拽点位行可排序，坐标旁准星可一键重采，... 菜单支持批量启用与批量修改间隔。\n"
            "3. 相对窗口坐标：在运行栏切换坐标系并拾取目标窗口，拖动或缩放窗口依然精准执行。\n"
            "4. 变量与切换规则：支持候选值预设、快捷切换与运行态按变量/窗口/进程/时段/像素色值热切换方案。\n"
            "5. 悬浮控制条支持快捷切换方案与变量；修改自动原子保存并保留备份；设置页支持检查新版本更新。")

    def refresh_scripts(self):
        directory = self.data_dir / "scripts"
        directory.mkdir(exist_ok=True)
        current = self.choice_script.currentText() if self.choice_script.count() else self.config.value("Config/Script", "")
        scripts[:] = sorted((path.name for path in directory.iterdir() if path.suffix.lower() in (".txt", ".json5")), reverse=True)
        self.scripts = scripts
        update_script_map()
        blocker = QSignalBlocker(self.choice_script)
        self.choice_script.clear()
        self.choice_script.addItems(self.scripts)
        if current in self.scripts:
            self.choice_script.setCurrentText(current)
        del blocker
        if hasattr(self, "choice_point_script"):
            p_blocker = QSignalBlocker(self.choice_point_script)
            cur_ps = self.choice_point_script.currentText()
            self.choice_point_script.clear()
            self.choice_point_script.addItems(self.scripts)
            if cur_ps in self.scripts:
                self.choice_point_script.setCurrentText(cur_ps)
            del p_blocker

    def get_script_path(self):
        name = self.choice_script.currentText()
        return str(self.data_dir / "scripts" / name) if name else ""

    def _save_script_config(self, *args):
        if not hasattr(self, "stimes"):
            return
        self.config.setValue("Config/LoopTimes", self.stimes.value())
        self.config.setValue("Config/Precision", self.mouse_move_interval_ms.value())
        self.config.setValue("Config/Script", self.choice_script.currentText())
        self.config.sync()

    def OnBtOpenScriptFilesButton(self):
        dialog = ScriptManagerDialog(self.data_dir / "scripts", self.choice_script.currentText(), self)
        dialog.exec()
        self.refresh_scripts()
        if dialog.selected_name and dialog.selected_name in self.scripts:
            self.choice_script.setCurrentText(dialog.selected_name)

    def OnBtrunButton(self):
        if self.state in (State.RUNNING, State.PAUSE_RUNNING):
            paused = self.state == State.RUNNING
            self.runthread.set_pause(paused)
            self.update_state(State.PAUSE_RUNNING if paused else State.RUNNING)
            self.set_status("脚本已暂停" if paused else "脚本运行中")
            return
        if self.state != State.IDLE or self.pick_overlay or self.runthread:
            return
        self.show_page(1)
        self.script_error_label.hide()
        self.runthread = RunScriptClass(self)
        self.runthread.finished.connect(self.handle_runscript_status)
        self.update_state(State.RUNNING)
        self.runthread.start()

    def stop_script(self):
        if self.runthread:
            self.runthread.stop()
            self.set_status("正在停止脚本…")
            self.btrun.setEnabled(False)
            self.bt_script_stop.setEnabled(False)
        elif self.state in (State.RECORDING, State.PAUSE_RECORDING):
            self.recordMethod()

    @Slot()
    def handle_runscript_status(self):
        thread = self.runthread
        if thread is None:
            return
        self.runthread = None
        self.update_state(State.IDLE)
        self.set_status(thread.message, thread.error_message or "可选择脚本再次运行", error=thread.outcome == "failed")
        self.script_error_label.setVisible(thread.outcome == "failed")
        self.script_error_label.setText(thread.error_message)
        thread.deleteLater()

    def recordMethod(self):
        if self.state in (State.RECORDING, State.PAUSE_RECORDING):
            if not self.record:
                self.update_state(State.IDLE)
                self.set_status("未录制到动作", "本次没有生成脚本。")
                return
            name = datetime.datetime.now().strftime("%m%d_%H%M%S_%f") + ".json5"
            try:
                with open(self.data_dir / "scripts" / name, "w", encoding="utf-8") as file:
                    json5.dump({"scripts": self.record}, file, ensure_ascii=False, indent=2)
            except OSError as exc:
                self.append_log(f"保存录制失败：{exc}")
                self.set_status("录制保存失败", str(exc), error=True)
                return
            self.record = []
            self.refresh_scripts()
            self.choice_script.setCurrentText(name)
            self.update_state(State.IDLE)
            self.set_status("录制已保存", name)
        elif self.state == State.IDLE and not self.pick_overlay:
            self.show_page(1)
            self.script_error_label.hide()
            self.record = []
            self.actioncount = 0
            Recorder.globals.latest_time = -1
            self.update_state(State.RECORDING)
            self.set_status("正在录制", "已录制 0 个动作")

    def OnBtrecordButton(self):
        if self.state in (State.RECORDING, State.PAUSE_RECORDING):
            # The stop button's down/up pair is captured before its clicked signal.
            while self.record and self.record[-1].get("event_type") == "EM" and len(self.record) >= 2:
                if self.record[-1].get("action_type") == "mouse left up" and self.record[-2].get("action_type") == "mouse left down":
                    self.record = self.record[:-2]
                break
        self.recordMethod()

    def pauseRecordMethod(self):
        if self.state == State.RECORDING:
            self.update_state(State.PAUSE_RECORDING)
            self.set_status("录制已暂停")
        elif self.state == State.PAUSE_RECORDING:
            Recorder.globals.latest_time = -1
            self.update_state(State.RECORDING)
            self.set_status("正在录制")

    def _sync_hotkey_values(self):
        self.multiclick_start_hotkey = self._hotkeys["multi_start"]
        self.multiclick_stop_hotkey = self._hotkeys["multi_stop"]
        self.multiclick_pick_hotkey = self._hotkeys["pick"]

    def OnHotkeyButton(self, btn_obj, key):
        self.hotkey_set_btn = btn_obj
        self._hotkey_being_set = key
        self.update_state(State.SETTING_HOT_KEYS)
        btn_obj.setText("请按快捷键…")
        self.hotkey_hint.setText("按新的按键或组合键，Esc 取消。")

    def _cancel_hotkey_setting(self, *args):
        if self._hotkey_being_set:
            self.hotkey_buttons[self._hotkey_being_set].setText(self._hotkeys[self._hotkey_being_set].upper())
            self._hotkey_being_set = None
            self.hotkey_set_btn = None
            self.update_state(State.IDLE)

    @staticmethod
    def _canonical_hotkey(key_name: str) -> str:
        return canonical_combo(key_name)

    def _find_profile_by_hotkey(self, key_name: str):
        canon = self._canonical_hotkey(key_name)
        if not canon:
            return None
        for name, profile in self.multiclick_profiles.items():
            hk = profile.get("switch_hotkey", "")
            if hk and self._canonical_hotkey(hk) == canon:
                return name
        return None

    def _find_variable_by_hotkey(self, key_name: str):
        canon = self._canonical_hotkey(key_name)
        if not canon:
            return None
        for var_name, hk in self.store.variable_hotkeys.items():
            if hk and self._canonical_hotkey(hk) == canon:
                return var_name
        return None

    def _dispatch_hotkey(self, key_name):
        if self._hotkey_being_set:
            if key_name == "escape":
                self._cancel_hotkey_setting()
                return True
            if key_name in (value for key, value in self._hotkeys.items() if key != self._hotkey_being_set):
                self.hotkey_hint.setText("该快捷键已被其他操作使用，请重新输入。")
                return True
            if self._find_profile_by_hotkey(key_name) or self._find_variable_by_hotkey(key_name):
                self.hotkey_hint.setText("该快捷键已被方案或变量切换键占用，请重新输入。")
                return True
            self._hotkeys[self._hotkey_being_set] = key_name
            for key, config_key in (("script_start", "StartHotKey"), ("script_stop", "StopHotKey"),
                                    ("record", "RecordHotKey"), ("multi_start", "MultiClickStartHotKey"),
                                    ("multi_stop", "MultiClickStopHotKey"), ("pick", "MultiClickPickHotKey")):
                self.config.setValue(f"Config/{config_key}", self._hotkeys[key])
                self.hotkey_buttons[key].setText(self._hotkeys[key].upper())
            self.config.sync()
            self._sync_hotkey_values()
            self._hotkey_being_set = None
            self.hotkey_set_btn = None
            self.hotkey_hint.setText("快捷键已保存，全局生效。")
            self.update_state(State.IDLE)
            return True
        action = next((key for key, value in self._hotkeys.items() if value == key_name), None)
        if not action:
            if not self.pick_overlay and not QApplication.activeModalWidget():
                if self.state in (State.IDLE, State.MULTI_RUNNING):
                    var_target = self._find_variable_by_hotkey(key_name)
                    if var_target and self.cycle_scene_variable(var_target) is not None:
                        return True
                if self.state == State.IDLE:
                    profile_target = self._find_profile_by_hotkey(key_name)
                    if profile_target:
                        self.load_selected_multiclick_profile(profile_target)
                        self.set_status("已切换方案", profile_target)
                        self.append_log(f"快捷键已切换至方案「{profile_target}」")
                        return True
            return False
        if QApplication.activeModalWidget():
            return True
        if self.pick_overlay:
            if action == "pick":
                self.pick_overlay.close()
            return True
        if action in ("multi_stop", "script_stop"):
            if self.multiclick_thread:
                self.stop_multiclick()
            else:
                self.stop_script()
        elif action == "multi_start":
            self.toggle_multiclick_start()
        elif action == "script_start":
            self.OnBtrunButton()
        elif action == "pick" and self.state == State.IDLE:
            self.start_stream_pick_points()
        elif action == "record":
            if self.state in (State.RECORDING, State.PAUSE_RECORDING):
                self.pauseRecordMethod()
            else:
                self.recordMethod()
        return True

    @Slot(ScriptEvent)
    def on_record_event(self, event):
        if event.event_type == "EK":
            key = event.action[1].lower()
            modifiers = Recorder.globals.key_combination_trigger
            if event.action_type == "key up":
                self._keys_down.discard(key)
                if key in self.keys_pool:
                    self.keys_pool.remove(key)
                if key in self._consumed_keys:
                    self._consumed_keys.discard(key)
                    return
            elif event.action_type == "key down":
                if key in self._keys_down and (self.state != State.RECORDING or key in self._consumed_keys):
                    return
                self._keys_down.add(key)
                if key in modifiers:
                    if key not in self.keys_pool:
                        self.keys_pool.append(key)
                else:
                    full_key = "+".join([*self.keys_pool, key])
                    if full_key in self._hotkeys.values() or self._hotkey_being_set:
                        # Modifier presses immediately before a hotkey belong
                        # to the hotkey, rather than the recorded action stream.
                        while self.record and self.record[-1].get("event_type") == "EK" and \
                                self.record[-1].get("action_type") == "key down" and \
                                self.record[-1]["action"][1].lower() in self.keys_pool:
                            self.record.pop()
                    if self._dispatch_hotkey(full_key):
                        self._consumed_keys.update([key, *self.keys_pool])
                        return
        elif event.action_type in ("mouse x1 down", "mouse x2 down", "mouse middle down"):
            key = {"mouse x1 down": "xbutton1", "mouse x2 down": "xbutton2", "mouse middle down": "middle"}[event.action_type]
            if self._dispatch_hotkey(key):
                return
        if self.state == State.RECORDING:
            content = copy.deepcopy(event.__dict__)
            if event.event_type == "EM" and not is_multiple_monitor():
                content["action"] = [f"{value}%" for value in event.action]
            content["type"] = "event"
            self.record.append(content)
            self.actioncount += 1
            self.set_status("正在录制", f"已录制 {self.actioncount} 个动作")
            self.append_log(str(event))

    @Slot(tuple)
    def cursor_pos_change(self, pos):
        self.label_cursor_pos.setText(f"鼠标位置：{pos[0]}, {pos[1]}")

    @Slot(str)
    def playtune(self, filename):
        if self.player.volume() > 0:
            self.player.setSource(QUrl.fromLocalFile(get_assets_path("sounds", filename)))
            self.player.play()

    def closeEvent(self, event):
        self.closing = True
        threads = [thread for thread in (self.multiclick_thread, self.runthread) if thread]
        for thread in threads:
            thread.stop()
        if any(not thread.wait(1000) for thread in threads):
            self.closing = False
            event.ignore()
            self.set_status("正在停止任务，完成后可退出")
            return
        if self._update_thread and self._update_thread.isRunning():
            self._update_thread.wait(500)
        if self.pick_overlay:
            self.pick_overlay.close()
        self._close_point_markers()
        if self.scene_rules_dialog:
            self.scene_rules_dialog.close()
        if self.floating_control:
            self.floating_control.close()
        if self._hooks_enabled:
            try:
                Recorder.dispose()
            except RuntimeError:
                pass
        self.config.sync()
        logger.remove(self._log_sink)
        event.accept()
