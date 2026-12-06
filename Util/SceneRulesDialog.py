"""Dialog for managing scene variables (with presets & cycle hotkeys), rules, and profile hotkeys."""
import copy
from typing import Dict, List

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QAbstractSpinBox, QCheckBox, QComboBox, QDialog,
    QDialogButtonBox, QDoubleSpinBox, QFormLayout, QFrame, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMessageBox, QSpinBox, QTabWidget, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from UIWorkbench import (
    KeyCaptureEdit, WORKBENCH_STYLE, button, color_swatch_icon, field, label,
)
from Util.Keys import canonical_combo, format_key_combo
from Util.Profiles import normalize_hotkey
from Util.ProfileStore import normalize_variable_hotkeys, normalize_variable_presets
from Util.Rules import (
    CONDITION_KIND_LABELS, KIND_OPERATORS, OPERATOR_LABELS,
    describe_condition, describe_rule, normalize_condition, normalize_rule,
    normalize_rules, normalize_variables, resolve_scene, sample_environment,
    sample_foreground_window,
)
from Util.Screen import PickColorOverlay


class KeyCaptureDialog(QDialog):
    """Lightweight modal dialog to capture a keyboard shortcut without hand-typing."""

    def __init__(self, title="录入快捷键", current="", parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setFixedWidth(340)
        self.setStyleSheet(WORKBENCH_STYLE)
        self.captured_combo = canonical_combo(current)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)
        layout.addWidget(label("点击下方输入框后，直接按下组合键（如 Ctrl+1、Alt+Q）。", "mutedText"))
        self.capture_edit = KeyCaptureEdit("点击后按组合键")
        self.capture_edit.set_combo(self.captured_combo)
        self.capture_edit.comboCaptured.connect(self._on_captured)
        layout.addWidget(self.capture_edit)

        row = QHBoxLayout()
        bt_clear = button("清除快捷键")
        bt_ok = button("确定", name="primaryButton")
        bt_cancel = button("取消")
        row.addWidget(bt_clear)
        row.addStretch()
        row.addWidget(bt_ok)
        row.addWidget(bt_cancel)
        layout.addLayout(row)

        bt_clear.clicked.connect(self._clear)
        bt_ok.clicked.connect(self.accept)
        bt_cancel.clicked.connect(self.reject)

        # Enter capture mode immediately when shown.
        self.capture_edit._capturing = True
        self.capture_edit.setFocus()

    def _on_captured(self, combo):
        self.captured_combo = combo

    def _clear(self):
        self.captured_combo = ""
        self.capture_edit.set_combo("")


class ConditionEditorDialog(QDialog):
    """Create or edit a single condition inside a scene rule."""

    def __init__(self, condition=None, variable_names=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("编辑条件")
        self.setMinimumWidth(470)
        self.setStyleSheet(WORKBENCH_STYLE)
        self._variable_names = list(variable_names or [])
        self._color_overlay = None
        self.result_condition = None

        cond = copy.deepcopy(condition) if condition else {
            "kind": "variable", "operator": "eq", "key": self._variable_names[0] if self._variable_names else "场景",
            "value": "", "x": 0, "y": 0, "tolerance": 12,
        }

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        form = QFormLayout()
        form.setSpacing(10)

        self.combo_kind = QComboBox()
        for key, text in CONDITION_KIND_LABELS.items():
            self.combo_kind.addItem(text, key)

        self.combo_op = QComboBox()

        self.combo_key = QComboBox()
        self.combo_key.setEditable(True)
        for name in self._variable_names:
            self.combo_key.addItem(name)

        value_row = QWidget()
        val_layout = QHBoxLayout(value_row)
        val_layout.setContentsMargins(0, 0, 0, 0)
        val_layout.setSpacing(8)
        self.color_swatch = QLabel()
        self.color_swatch.setFixedSize(26, 26)
        self.color_swatch.setToolTip("目标颜色预览")
        self.edit_value = QLineEdit()
        self.edit_value.setPlaceholderText("输入比较值、窗口标题、进程名、时间段(09:00-18:00)或颜色(#RRGGBB)")
        val_layout.addWidget(self.color_swatch)
        val_layout.addWidget(self.edit_value, 1)

        coord_row = QWidget()
        coord_layout = QHBoxLayout(coord_row)
        coord_layout.setContentsMargins(0, 0, 0, 0)
        coord_layout.setSpacing(8)
        self.spin_x = QSpinBox()
        self.spin_y = QSpinBox()
        for spin in (self.spin_x, self.spin_y):
            spin.setRange(-100000, 100000)
            spin.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.spin_tol = QSpinBox()
        self.spin_tol.setRange(0, 255)
        self.spin_tol.setPrefix("±")
        self.spin_tol.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.bt_pick_color = button("屏幕取色", "target")
        coord_layout.addWidget(label("X", "fieldLabel"))
        coord_layout.addWidget(self.spin_x, 1)
        coord_layout.addWidget(label("Y", "fieldLabel"))
        coord_layout.addWidget(self.spin_y, 1)
        coord_layout.addWidget(label("容差", "fieldLabel"))
        coord_layout.addWidget(self.spin_tol)
        coord_layout.addWidget(self.bt_pick_color)

        self.bt_capture_window = button("填入当前活动窗口", "window")

        self.label_key = label("变量名", "fieldLabel")
        self.label_value = label("匹配值", "fieldLabel")
        self.label_coord = label("采样坐标", "fieldLabel")
        self.label_helper = label("快捷填入", "fieldLabel")

        form.addRow("条件类型", self.combo_kind)
        form.addRow("判断方式", self.combo_op)
        form.addRow(self.label_key, self.combo_key)
        form.addRow(self.label_value, value_row)
        form.addRow(self.label_coord, coord_row)
        form.addRow(self.label_helper, self.bt_capture_window)
        self.coord_row = coord_row
        layout.addLayout(form)

        self.hint_label = label("", "smallNote")
        self.hint_label.setWordWrap(True)
        layout.addWidget(self.hint_label)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("确定")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.combo_kind.currentIndexChanged.connect(self._on_kind_changed)
        self.edit_value.textChanged.connect(self._refresh_color_swatch)
        self.bt_pick_color.clicked.connect(self._pick_screen_color)
        self.bt_capture_window.clicked.connect(self._capture_current_window)

        self.combo_kind.setCurrentIndex(max(0, self.combo_kind.findData(cond.get("kind", "variable"))))
        self._on_kind_changed()
        op_index = self.combo_op.findData(cond.get("operator"))
        if op_index >= 0:
            self.combo_op.setCurrentIndex(op_index)
        self.combo_key.setCurrentText(cond.get("key", ""))
        self.edit_value.setText(cond.get("value", ""))
        self.spin_x.setValue(int(cond.get("x", 0)))
        self.spin_y.setValue(int(cond.get("y", 0)))
        self.spin_tol.setValue(int(cond.get("tolerance", 12)))
        self._refresh_color_swatch()

    def _refresh_color_swatch(self):
        text = self.edit_value.text().strip()
        if text and not text.startswith("#") and len(text) == 6:
            text = "#" + text
        valid = QColor.isValidColorName(text)
        bg = text if valid else "#F3F4F6"
        self.color_swatch.setStyleSheet(
            f"background:{bg}; border:1px solid #B7BEC8; border-radius:5px;"
        )

    def _on_kind_changed(self):
        kind = self.combo_kind.currentData()
        previous_op = self.combo_op.currentData()
        blocker = QSignalBlocker(self.combo_op)
        self.combo_op.clear()
        for op in KIND_OPERATORS[kind]:
            self.combo_op.addItem(OPERATOR_LABELS[op], op)
        idx = self.combo_op.findData(previous_op)
        if idx >= 0:
            self.combo_op.setCurrentIndex(idx)
        del blocker

        is_var = kind == "variable"
        is_pixel = kind == "pixel_color"
        is_window = kind in ("window_title", "process_name")

        self.label_key.setVisible(is_var)
        self.combo_key.setVisible(is_var)
        self.color_swatch.setVisible(is_pixel)
        self.label_coord.setVisible(is_pixel)
        self.coord_row.setVisible(is_pixel)
        self.label_helper.setVisible(is_window)
        self.bt_capture_window.setVisible(is_window)

        hints = {
            "variable": "按变量值判断，支持文本比较与数值大小比较（如 阶段 >= 2）。",
            "window_title": "按前台活动窗口标题匹配，不区分大小写（例如：Chrome、记事本）。",
            "process_name": "按前台进程名匹配，不区分大小写（例如：chrome.exe、notepad.exe）。",
            "time_range": "格式为 HH:MM-HH:MM，支持跨夜时段（例如：22:00-06:00）。",
            "pixel_color": "检测指定物理坐标像素颜色，格式为 #RRGGBB；容差为 RGB 单通道最大差值。",
        }
        self.hint_label.setText(hints.get(kind, ""))
        if is_pixel and not self.edit_value.text().strip():
            self.edit_value.setText("#FFFFFF")
        self._refresh_color_swatch()

    def _capture_current_window(self):
        title, process = sample_foreground_window()
        kind = self.combo_kind.currentData()
        value = title if kind == "window_title" else process
        if value:
            self.edit_value.setText(value)
        else:
            QMessageBox.information(self, "提示", "未能读取到当前窗口信息，请手动输入。")

    def _pick_screen_color(self):
        self.hide()
        if self.parent():
            self.parent().hide()
        self._color_overlay = PickColorOverlay()
        self._color_overlay.colorPicked.connect(self._on_color_picked)
        self._color_overlay.finished.connect(self._on_color_pick_finished)
        self._color_overlay.show()
        self._color_overlay.raise_()
        self._color_overlay.activateWindow()

    def _on_color_picked(self, x, y, color_hex):
        self.spin_x.setValue(x)
        self.spin_y.setValue(y)
        self.edit_value.setText(color_hex)

    def _on_color_pick_finished(self):
        overlay = self._color_overlay
        self._color_overlay = None
        if overlay:
            overlay.deleteLater()
        if self.parent():
            self.parent().show()
        self.show()
        self.raise_()
        self.activateWindow()

    def _on_accept(self):
        raw = {
            "kind": self.combo_kind.currentData(),
            "operator": self.combo_op.currentData(),
            "key": self.combo_key.currentText().strip(),
            "value": self.edit_value.text().strip(),
            "x": self.spin_x.value(),
            "y": self.spin_y.value(),
            "tolerance": self.spin_tol.value(),
        }
        try:
            self.result_condition = normalize_condition(raw)
        except ValueError as exc:
            QMessageBox.warning(self, "条件无效", str(exc))
            return
        self.accept()


class SceneRulesDialog(QDialog):
    """Manage scene variables, presets, cycle hotkeys, routing rules, and profile hotkeys."""

    configApplied = Signal()

    def __init__(self, owner, parent=None):
        super().__init__(parent or owner)
        self.owner = owner
        self.setWindowTitle("变量与自动切换规则")
        self.setMinimumSize(820, 580)
        self.setStyleSheet(WORKBENCH_STYLE)

        self._variables: Dict[str, str] = {}
        self._rules: List[dict] = []
        self._selected_rule = -1
        self._populating_rule = False
        self._reloading = False
        self._dirty = False

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(12)

        top = QHBoxLayout()
        top.addWidget(label("根据变量、窗口、时段或屏幕颜色，自动切换对应的连点方案。", "mutedText"))
        top.addStretch()
        self.check_auto_switch = QCheckBox("运行时按规则自动切换")
        self.check_pause_unmatched = QCheckBox("未命中规则时暂停等待")
        top.addWidget(self.check_auto_switch)
        top.addWidget(self.check_pause_unmatched)
        root.addLayout(top)

        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)

        self._build_variables_tab()
        self._build_rules_tab()
        self._build_hotkeys_tab()

        footer = QHBoxLayout()
        self.bt_test_match = button("检测当前命中结果", "target")
        self.match_result_label = label("", "smallNote")
        self.match_result_label.setWordWrap(True)
        footer.addWidget(self.bt_test_match)
        footer.addWidget(self.match_result_label, 1)
        self.bt_close = button("关闭")
        self.bt_apply = button("保存并生效", "check", "primaryButton")
        footer.addWidget(self.bt_close)
        footer.addWidget(self.bt_apply)
        root.addLayout(footer)

        self.check_auto_switch.toggled.connect(self._mark_dirty)
        self.check_pause_unmatched.toggled.connect(self._mark_dirty)
        self.bt_test_match.clicked.connect(self.test_current_match)
        self.bt_apply.clicked.connect(self.apply_changes)
        self.bt_close.clicked.connect(self.close)

    def _mark_dirty(self, *args):
        if self._reloading or self._populating_rule:
            return
        self._dirty = True
        if not self.match_result_label.text() or self.match_result_label.text().startswith("✓"):
            self.match_result_label.setText("● 有未保存的修改")

    def is_dirty(self) -> bool:
        return self._dirty

    def _build_variables_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        layout.addWidget(label(
            "自定义工作台变量。填写候选值（如 日常,副本,挂机）后可在侧栏、悬浮条或按轮换快捷键一键切换。",
            "mutedText",
        ))

        self.var_table = QTableWidget(0, 4)
        self.var_table.setHorizontalHeaderLabels(["变量名", "当前值", "候选值（逗号分隔）", "轮换快捷键"])
        self.var_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.var_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.var_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.var_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.var_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.var_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.var_table.itemChanged.connect(self._mark_dirty)
        layout.addWidget(self.var_table, 1)

        bar = QHBoxLayout()
        self.bt_var_add = button("添加变量", "plus")
        self.bt_var_hotkey = button("录入轮换快捷键", "key")
        self.bt_var_hotkey_clear = button("清除快捷键")
        self.bt_var_delete = button("删除选中变量", name="dangerButton")
        bar.addWidget(self.bt_var_add)
        bar.addWidget(self.bt_var_hotkey)
        bar.addWidget(self.bt_var_hotkey_clear)
        bar.addWidget(self.bt_var_delete)
        bar.addStretch()
        layout.addLayout(bar)

        self.bt_var_add.clicked.connect(self._add_variable_row)
        self.bt_var_hotkey.clicked.connect(self._capture_variable_hotkey)
        self.bt_var_hotkey_clear.clicked.connect(self._clear_variable_hotkey)
        self.bt_var_delete.clicked.connect(self._delete_variable_row)
        self.tabs.addTab(tab, "变量管理")

    def _build_rules_tab(self):
        tab = QWidget()
        layout = QHBoxLayout(tab)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(14)

        left = QVBoxLayout()
        left.setSpacing(8)
        left.addWidget(label("规则列表（按从上到下优先级匹配）", "fieldLabel"))
        self.rule_list = QListWidget()
        self.rule_list.setObjectName("pointList")
        self.rule_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.rule_list.setWordWrap(True)
        self.rule_list.currentRowChanged.connect(self._on_rule_selected)
        left.addWidget(self.rule_list, 1)

        left_actions = QHBoxLayout()
        self.bt_rule_add = button("新建", "plus")
        self.bt_rule_copy = button("复制", "copy")
        self.bt_rule_up = button("上移", "up")
        self.bt_rule_down = button("下移", "down")
        self.bt_rule_del = button("删除", name="dangerButton")
        for control in (self.bt_rule_add, self.bt_rule_copy, self.bt_rule_up, self.bt_rule_down, self.bt_rule_del):
            left_actions.addWidget(control)
        left.addLayout(left_actions)
        layout.addLayout(left, 5)

        right_frame = QFrame()
        right_frame.setObjectName("inspector")
        right = QVBoxLayout(right_frame)
        right.setContentsMargins(14, 12, 14, 12)
        right.setSpacing(10)
        right.addWidget(label("规则详情", "inspectorTitle"))

        self.check_rule_enabled = QCheckBox("启用此规则")
        self.edit_rule_name = QLineEdit()
        self.combo_rule_target = QComboBox()
        self.combo_rule_logic = QComboBox()
        self.combo_rule_logic.addItem("全部条件满足 (AND)", True)
        self.combo_rule_logic.addItem("任一条件满足 (OR)", False)

        self.spin_rule_scale = QDoubleSpinBox()
        self.spin_rule_scale.setRange(0.1, 20.0)
        self.spin_rule_scale.setSingleStep(0.1)
        self.spin_rule_scale.setDecimals(2)
        self.spin_rule_scale.setSuffix(" ×")
        self.spin_rule_scale.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.spin_rule_offset_x = QSpinBox()
        self.spin_rule_offset_y = QSpinBox()
        for spin in (self.spin_rule_offset_x, self.spin_rule_offset_y):
            spin.setRange(-10000, 10000)
            spin.setSuffix(" px")
            spin.setButtonSymbols(QAbstractSpinBox.NoButtons)

        right.addWidget(self.check_rule_enabled)
        right.addWidget(field("规则名称", self.edit_rule_name))
        row_target = QHBoxLayout()
        row_target.addWidget(field("命中后切换至方案", self.combo_rule_target), 1)
        row_target.addWidget(field("条件组合", self.combo_rule_logic), 1)
        right.addLayout(row_target)

        row_override = QHBoxLayout()
        row_override.addWidget(field("间隔倍率", self.spin_rule_scale), 1)
        row_override.addWidget(field("X 坐标偏移", self.spin_rule_offset_x), 1)
        row_override.addWidget(field("Y 坐标偏移", self.spin_rule_offset_y), 1)
        right.addLayout(row_override)

        right.addWidget(label("触发条件", "fieldLabel"))
        self.cond_list = QListWidget()
        self.cond_list.setObjectName("pointList")
        self.cond_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.cond_list.setWordWrap(True)
        self.cond_list.itemDoubleClicked.connect(lambda _: self._edit_condition())
        right.addWidget(self.cond_list, 1)

        cond_bar = QHBoxLayout()
        self.bt_cond_add = button("添加条件", "plus")
        self.bt_cond_edit = button("编辑条件")
        self.bt_cond_del = button("删除条件", name="dangerButton")
        cond_bar.addWidget(self.bt_cond_add)
        cond_bar.addWidget(self.bt_cond_edit)
        cond_bar.addWidget(self.bt_cond_del)
        cond_bar.addStretch()
        right.addLayout(cond_bar)

        layout.addWidget(right_frame, 6)

        self.bt_rule_add.clicked.connect(self._add_rule)
        self.bt_rule_copy.clicked.connect(self._copy_rule)
        self.bt_rule_up.clicked.connect(lambda: self._move_rule(-1))
        self.bt_rule_down.clicked.connect(lambda: self._move_rule(1))
        self.bt_rule_del.clicked.connect(self._delete_rule)
        self.bt_cond_add.clicked.connect(self._add_condition)
        self.bt_cond_edit.clicked.connect(self._edit_condition)
        self.bt_cond_del.clicked.connect(self._delete_condition)

        self.check_rule_enabled.toggled.connect(self._sync_current_rule_fields)
        self.edit_rule_name.editingFinished.connect(self._sync_current_rule_fields)
        self.combo_rule_target.activated.connect(self._sync_current_rule_fields)
        self.combo_rule_logic.activated.connect(self._sync_current_rule_fields)
        self.spin_rule_scale.editingFinished.connect(self._sync_current_rule_fields)
        self.spin_rule_offset_x.editingFinished.connect(self._sync_current_rule_fields)
        self.spin_rule_offset_y.editingFinished.connect(self._sync_current_rule_fields)

        self.tabs.addTab(tab, "切换规则")

    def _build_hotkeys_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        layout.addWidget(label("选中方案后点击“录入快捷键”直接按键盘组合键；空闲时按键可瞬间切换到对应方案。", "mutedText"))

        self.hotkey_table = QTableWidget(0, 2)
        self.hotkey_table.setHorizontalHeaderLabels(["方案名称", "快捷切换键"])
        self.hotkey_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.hotkey_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.hotkey_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.hotkey_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.hotkey_table.itemChanged.connect(self._mark_dirty)
        self.hotkey_table.itemDoubleClicked.connect(lambda _: self._capture_profile_hotkey())
        layout.addWidget(self.hotkey_table, 1)

        hk_bar = QHBoxLayout()
        self.bt_hk_capture = button("录入快捷键", "key")
        self.bt_hk_clear = button("清除选中快捷键")
        hk_bar.addWidget(self.bt_hk_capture)
        hk_bar.addWidget(self.bt_hk_clear)
        hk_bar.addStretch()
        layout.addLayout(hk_bar)

        self.bt_hk_capture.clicked.connect(self._capture_profile_hotkey)
        self.bt_hk_clear.clicked.connect(self._clear_profile_hotkey)
        self.tabs.addTab(tab, "方案快捷键")

    def reload_from_owner(self):
        self._reloading = True
        store = self.owner.store
        self._variables = copy.deepcopy(store.variables)
        self._rules = copy.deepcopy(store.rules)
        self.check_auto_switch.setChecked(store.auto_switch)
        self.check_pause_unmatched.setChecked(store.pause_when_unmatched)

        # Populate variables table
        v_blocker = QSignalBlocker(self.var_table)
        self.var_table.setRowCount(0)
        for key, value in self._variables.items():
            row = self.var_table.rowCount()
            self.var_table.insertRow(row)
            presets_text = ", ".join(store.variable_presets.get(key, []))
            hk_text = format_key_combo(store.variable_hotkeys.get(key, ""))
            self.var_table.setItem(row, 0, QTableWidgetItem(key))
            self.var_table.setItem(row, 1, QTableWidgetItem(value))
            self.var_table.setItem(row, 2, QTableWidgetItem(presets_text))
            self.var_table.setItem(row, 3, QTableWidgetItem(hk_text))
        del v_blocker

        # Populate target profiles dropdown
        blocker = QSignalBlocker(self.combo_rule_target)
        self.combo_rule_target.clear()
        for name in store.profiles.keys():
            self.combo_rule_target.addItem(name, name)
        del blocker

        # Populate profile switch hotkeys table
        h_blocker = QSignalBlocker(self.hotkey_table)
        self.hotkey_table.setRowCount(0)
        for name, profile in store.profiles.items():
            row = self.hotkey_table.rowCount()
            self.hotkey_table.insertRow(row)
            name_item = QTableWidgetItem(name)
            name_item.setFlags(name_item.flags() & ~Qt.ItemIsEditable)
            hotkey_item = QTableWidgetItem(format_key_combo(profile.get("switch_hotkey", "")))
            self.hotkey_table.setItem(row, 0, name_item)
            self.hotkey_table.setItem(row, 1, hotkey_item)
        if self.hotkey_table.rowCount():
            self.hotkey_table.selectRow(0)
        del h_blocker

        self._selected_rule = 0 if self._rules else -1
        self._refresh_rule_list()
        self._populate_rule_editor()
        self.match_result_label.setText("")
        self._reloading = False
        self._dirty = False

    def _collect_variable_bundle(self):
        raw_vars = {}
        raw_presets = {}
        raw_hotkeys = {}
        for row in range(self.var_table.rowCount()):
            key_item = self.var_table.item(row, 0)
            val_item = self.var_table.item(row, 1)
            pre_item = self.var_table.item(row, 2)
            hk_item = self.var_table.item(row, 3)
            key = key_item.text().strip() if key_item else ""
            val = val_item.text().strip() if val_item else ""
            pre = pre_item.text().strip() if pre_item else ""
            hk = hk_item.text().strip() if hk_item else ""
            if not key and not val and not pre and not hk:
                continue
            if not key:
                raise ValueError(f"第 {row + 1} 行变量名不能为空")
            if key in raw_vars:
                raise ValueError(f"重复的变量名：{key}")
            raw_vars[key] = val
            if pre:
                raw_presets[key] = pre
            if hk:
                raw_hotkeys[key] = hk
        return (
            normalize_variables(raw_vars),
            normalize_variable_presets(raw_presets),
            normalize_variable_hotkeys(raw_hotkeys),
        )

    def _collect_variables(self) -> Dict[str, str]:
        return self._collect_variable_bundle()[0]

    def _add_variable_row(self):
        row = self.var_table.rowCount()
        self.var_table.insertRow(row)
        default_name = "场景" if row == 0 else f"变量{row + 1}"
        self.var_table.setItem(row, 0, QTableWidgetItem(default_name))
        self.var_table.setItem(row, 1, QTableWidgetItem("默认"))
        self.var_table.setItem(row, 2, QTableWidgetItem("默认, 方案二" if row == 0 else ""))
        self.var_table.setItem(row, 3, QTableWidgetItem(""))
        self.var_table.selectRow(row)
        self.var_table.editItem(self.var_table.item(row, 0))
        self._mark_dirty()

    def _capture_variable_hotkey(self):
        row = self.var_table.currentRow()
        if row < 0:
            return
        current = self.var_table.item(row, 3).text() if self.var_table.item(row, 3) else ""
        dialog = KeyCaptureDialog("录入变量轮换快捷键", current, self)
        if dialog.exec() == QDialog.Accepted:
            self.var_table.setItem(row, 3, QTableWidgetItem(format_key_combo(dialog.captured_combo)))
            self._mark_dirty()

    def _clear_variable_hotkey(self):
        row = self.var_table.currentRow()
        if row >= 0:
            self.var_table.setItem(row, 3, QTableWidgetItem(""))
            self._mark_dirty()

    def _delete_variable_row(self):
        row = self.var_table.currentRow()
        if row >= 0:
            self.var_table.removeRow(row)
            self._mark_dirty()

    def _capture_profile_hotkey(self):
        row = self.hotkey_table.currentRow()
        if row < 0:
            return
        current = self.hotkey_table.item(row, 1).text() if self.hotkey_table.item(row, 1) else ""
        name = self.hotkey_table.item(row, 0).text()
        dialog = KeyCaptureDialog(f"为“{name}”录入切换快捷键", current, self)
        if dialog.exec() == QDialog.Accepted:
            self.hotkey_table.setItem(row, 1, QTableWidgetItem(format_key_combo(dialog.captured_combo)))
            self._mark_dirty()

    def _clear_profile_hotkey(self):
        row = self.hotkey_table.currentRow()
        if row >= 0:
            self.hotkey_table.setItem(row, 1, QTableWidgetItem(""))
            self._mark_dirty()

    def _refresh_rule_list(self):
        blocker = QSignalBlocker(self.rule_list)
        self.rule_list.clear()
        for index, rule in enumerate(self._rules, 1):
            prefix = "●" if rule.get("enabled", True) else "○"
            item = QListWidgetItem(f"{prefix} {index:02d}. {rule['name']}\n    {describe_rule(rule)}")
            self.rule_list.addItem(item)
        if 0 <= self._selected_rule < len(self._rules):
            self.rule_list.setCurrentRow(self._selected_rule)
        del blocker
        self._update_rule_buttons()

    def _on_rule_selected(self, row):
        self._selected_rule = row if 0 <= row < len(self._rules) else -1
        self._populate_rule_editor()

    def _populate_rule_editor(self):
        self._populating_rule = True
        valid = 0 <= self._selected_rule < len(self._rules)
        rule = self._rules[self._selected_rule] if valid else None
        for control in (self.check_rule_enabled, self.edit_rule_name, self.combo_rule_target,
                        self.combo_rule_logic, self.spin_rule_scale, self.spin_rule_offset_x,
                        self.spin_rule_offset_y, self.cond_list, self.bt_cond_add,
                        self.bt_cond_edit, self.bt_cond_del):
            control.setEnabled(valid)
        if rule:
            self.check_rule_enabled.setChecked(bool(rule.get("enabled", True)))
            self.edit_rule_name.setText(rule.get("name", ""))
            idx = self.combo_rule_target.findData(rule.get("target_profile", ""))
            self.combo_rule_target.setCurrentIndex(max(0, idx))
            logic_idx = self.combo_rule_logic.findData(bool(rule.get("match_all", True)))
            self.combo_rule_logic.setCurrentIndex(max(0, logic_idx))
            self.spin_rule_scale.setValue(float(rule.get("interval_scale", 1.0)))
            self.spin_rule_offset_x.setValue(int(rule.get("offset_x", 0)))
            self.spin_rule_offset_y.setValue(int(rule.get("offset_y", 0)))
            self.cond_list.clear()
            for cond in rule.get("conditions", []):
                item = QListWidgetItem(describe_condition(cond))
                if cond.get("kind") == "pixel_color":
                    item.setIcon(color_swatch_icon(cond.get("value", "#000000")))
                self.cond_list.addItem(item)
            if self.cond_list.count():
                self.cond_list.setCurrentRow(0)
        else:
            self.check_rule_enabled.setChecked(False)
            self.edit_rule_name.clear()
            self.cond_list.clear()
        self._populating_rule = False
        self._update_rule_buttons()

    def _update_rule_buttons(self):
        valid = 0 <= self._selected_rule < len(self._rules)
        self.bt_rule_copy.setEnabled(valid)
        self.bt_rule_del.setEnabled(valid)
        self.bt_rule_up.setEnabled(valid and self._selected_rule > 0)
        self.bt_rule_down.setEnabled(valid and self._selected_rule < len(self._rules) - 1)
        has_cond = valid and self.cond_list.currentRow() >= 0
        self.bt_cond_edit.setEnabled(has_cond)
        self.bt_cond_del.setEnabled(has_cond and len(self._rules[self._selected_rule].get("conditions", [])) > 1)

    def _sync_current_rule_fields(self, *args):
        if self._populating_rule or not (0 <= self._selected_rule < len(self._rules)):
            return
        rule = self._rules[self._selected_rule]
        rule["enabled"] = self.check_rule_enabled.isChecked()
        name = self.edit_rule_name.text().strip()
        if name:
            rule["name"] = name
        target = self.combo_rule_target.currentData()
        if target:
            rule["target_profile"] = target
        rule["match_all"] = bool(self.combo_rule_logic.currentData())
        rule["interval_scale"] = round(self.spin_rule_scale.value(), 2)
        rule["offset_x"] = self.spin_rule_offset_x.value()
        rule["offset_y"] = self.spin_rule_offset_y.value()
        self._refresh_rule_list()
        self._mark_dirty()

    def _add_rule(self):
        target = self.owner.store.active_name
        try:
            current_vars = self._collect_variables()
        except ValueError:
            current_vars = self._variables
        first_var = next(iter(current_vars.keys()), "场景")
        first_val = current_vars.get(first_var, "默认")
        rule = normalize_rule({
            "enabled": True,
            "name": f"规则 {len(self._rules) + 1}",
            "match_all": True,
            "conditions": [{"kind": "variable", "operator": "eq", "key": first_var, "value": first_val}],
            "target_profile": target,
            "interval_scale": 1.0,
            "offset_x": 0,
            "offset_y": 0,
        }, len(self._rules) + 1)
        self._rules.append(rule)
        self._selected_rule = len(self._rules) - 1
        self._refresh_rule_list()
        self._populate_rule_editor()
        self._mark_dirty()

    def _copy_rule(self):
        if not (0 <= self._selected_rule < len(self._rules)):
            return
        cloned = copy.deepcopy(self._rules[self._selected_rule])
        cloned["name"] += " 副本"
        self._selected_rule += 1
        self._rules.insert(self._selected_rule, cloned)
        self._refresh_rule_list()
        self._populate_rule_editor()
        self._mark_dirty()

    def _move_rule(self, delta):
        target = self._selected_rule + delta
        if not (0 <= self._selected_rule < len(self._rules)) or not (0 <= target < len(self._rules)):
            return
        self._rules[self._selected_rule], self._rules[target] = self._rules[target], self._rules[self._selected_rule]
        self._selected_rule = target
        self._refresh_rule_list()
        self._populate_rule_editor()
        self._mark_dirty()

    def _delete_rule(self):
        if not (0 <= self._selected_rule < len(self._rules)):
            return
        self._rules.pop(self._selected_rule)
        self._selected_rule = min(self._selected_rule, len(self._rules) - 1)
        self._refresh_rule_list()
        self._populate_rule_editor()
        self._mark_dirty()

    def _current_var_names(self):
        names = []
        for row in range(self.var_table.rowCount()):
            item = self.var_table.item(row, 0)
            if item and item.text().strip():
                names.append(item.text().strip())
        return names

    def _add_condition(self):
        if not (0 <= self._selected_rule < len(self._rules)):
            return
        dialog = ConditionEditorDialog(variable_names=self._current_var_names(), parent=self)
        if dialog.exec() == QDialog.Accepted and dialog.result_condition:
            self._rules[self._selected_rule]["conditions"].append(dialog.result_condition)
            self._refresh_rule_list()
            self._populate_rule_editor()
            self._mark_dirty()

    def _edit_condition(self):
        if not (0 <= self._selected_rule < len(self._rules)):
            return
        cond_row = self.cond_list.currentRow()
        conditions = self._rules[self._selected_rule]["conditions"]
        if not (0 <= cond_row < len(conditions)):
            return
        dialog = ConditionEditorDialog(conditions[cond_row], variable_names=self._current_var_names(), parent=self)
        if dialog.exec() == QDialog.Accepted and dialog.result_condition:
            conditions[cond_row] = dialog.result_condition
            self._refresh_rule_list()
            self._populate_rule_editor()
            self.cond_list.setCurrentRow(cond_row)
            self._mark_dirty()

    def _delete_condition(self):
        if not (0 <= self._selected_rule < len(self._rules)):
            return
        cond_row = self.cond_list.currentRow()
        conditions = self._rules[self._selected_rule]["conditions"]
        if len(conditions) <= 1 or not (0 <= cond_row < len(conditions)):
            return
        conditions.pop(cond_row)
        self._refresh_rule_list()
        self._populate_rule_editor()
        self._mark_dirty()

    def test_current_match(self):
        self._sync_current_rule_fields()
        try:
            variables = self._collect_variables()
            rules = normalize_rules(self._rules)
        except ValueError as exc:
            self.match_result_label.setText(f"配置有误：{exc}")
            return None
        snapshot = sample_environment(variables)
        match = resolve_scene(rules, snapshot, self.owner.store.profiles)
        if match:
            text = f"当前命中：规则「{match.rule_name}」→ 方案「{match.target_profile}」"
        else:
            win_info = snapshot.process_name or snapshot.window_title or "无"
            text = f"当前未命中任何规则（当前窗口：{win_info}）"
        self.match_result_label.setText(text)
        return match

    def apply_changes(self):
        self._sync_current_rule_fields()
        try:
            variables, presets, var_hotkeys = self._collect_variable_bundle()
            rules = normalize_rules(self._rules)
            system_hotkeys = {canonical_combo(v) for v in self.owner._hotkeys.values() if v}
            used_hotkeys = {}
            profile_hotkeys = {}
            for row in range(self.hotkey_table.rowCount()):
                name = self.hotkey_table.item(row, 0).text()
                hk = normalize_hotkey(self.hotkey_table.item(row, 1).text() if self.hotkey_table.item(row, 1) else "")
                if hk:
                    if hk in system_hotkeys:
                        raise ValueError(f"方案“{name}”的快捷键 {format_key_combo(hk)} 与全局操作快捷键冲突")
                    if hk in used_hotkeys:
                        raise ValueError(f"方案“{name}”与“{used_hotkeys[hk]}”的快捷键 {format_key_combo(hk)} 重复")
                    used_hotkeys[hk] = f"方案“{name}”"
                profile_hotkeys[name] = hk
            for var_name, hk in var_hotkeys.items():
                if hk in system_hotkeys:
                    raise ValueError(f"变量“{var_name}”的快捷键 {format_key_combo(hk)} 与全局操作快捷键冲突")
                if hk in used_hotkeys:
                    raise ValueError(f"变量“{var_name}”与{used_hotkeys[hk]}的快捷键 {format_key_combo(hk)} 重复")
                used_hotkeys[hk] = f"变量“{var_name}”"
        except ValueError as exc:
            QMessageBox.warning(self, "无法保存", str(exc))
            return False

        self.owner.apply_scene_config(
            variables=variables,
            rules=rules,
            auto_switch=self.check_auto_switch.isChecked(),
            pause_when_unmatched=self.check_pause_unmatched.isChecked(),
            profile_hotkeys=profile_hotkeys,
            variable_presets=presets,
            variable_hotkeys=var_hotkeys,
        )
        self._dirty = False
        self.configApplied.emit()
        self.match_result_label.setText("✓ 已保存并生效")
        return True

    def closeEvent(self, event):
        if self._dirty and not getattr(self.owner, "closing", False):
            answer = QMessageBox.question(
                self, "尚未保存", "变量或规则已修改但尚未保存，是否先保存再关闭？",
                QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
                QMessageBox.Save,
            )
            if answer == QMessageBox.Cancel:
                event.ignore()
                return
            if answer == QMessageBox.Save and not self.apply_changes():
                event.ignore()
                return
            self._dirty = False
        event.accept()
