"""Workbench-styled script manager dialog supporting any isolated data directory."""
import os
from pathlib import Path
import platform
import shutil
import subprocess

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QInputDialog,
    QListWidget, QMessageBox, QVBoxLayout,
)

from UIWorkbench import WORKBENCH_STYLE, button, label


VALID_SCRIPT_SUFFIXES = (".json5", ".txt")


def open_path_in_os(path: Path):
    target = str(path)
    system_name = platform.system()
    if system_name == "Windows":
        os.startfile(target)
    elif system_name == "Darwin":
        subprocess.Popen(["open", target])
    else:
        subprocess.Popen(["xdg-open", target])


class ScriptManagerDialog(QDialog):
    def __init__(self, scripts_dir, selected_name="", parent=None):
        super().__init__(parent)
        self.scripts_dir = Path(scripts_dir)
        self.scripts_dir.mkdir(parents=True, exist_ok=True)
        self.selected_name = selected_name
        self.setWindowTitle("管理脚本")
        self.setMinimumSize(520, 380)
        self.setStyleSheet(WORKBENCH_STYLE)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        layout.addWidget(label("脚本文件列表", "inspectorTitle"))
        path_label = label(str(self.scripts_dir), "smallNote")
        path_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(path_label)

        self.list_widget = QListWidget()
        self.list_widget.setObjectName("pointList")
        self.list_widget.itemDoubleClicked.connect(lambda _: self.edit_selected())
        self.list_widget.currentTextChanged.connect(self._on_selection_changed)
        layout.addWidget(self.list_widget, 1)

        actions = QHBoxLayout()
        self.bt_import = button("导入脚本", "plus")
        self.bt_edit = button("编辑", "log")
        self.bt_rename = button("重命名")
        self.bt_delete = button("删除", name="dangerButton")
        self.bt_open_dir = button("打开目录", "window")
        for control in (self.bt_import, self.bt_edit, self.bt_rename, self.bt_delete, self.bt_open_dir):
            actions.addWidget(control)
        actions.addStretch()
        layout.addLayout(actions)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.button(QDialogButtonBox.Close).setText("完成")
        buttons.rejected.connect(self.accept)
        layout.addWidget(buttons)

        self.bt_import.clicked.connect(self.import_script)
        self.bt_edit.clicked.connect(self.edit_selected)
        self.bt_rename.clicked.connect(self.rename_selected)
        self.bt_delete.clicked.connect(self.delete_selected)
        self.bt_open_dir.clicked.connect(self.open_folder)

        self.refresh_list(selected_name)

    def refresh_list(self, preferred_name=None):
        target = preferred_name if preferred_name is not None else self.current_name()
        names = sorted(
            (p.name for p in self.scripts_dir.iterdir()
             if p.is_file() and p.suffix.lower() in VALID_SCRIPT_SUFFIXES),
            reverse=True,
        )
        self.list_widget.clear()
        self.list_widget.addItems(names)
        if target in names:
            self.list_widget.setCurrentRow(names.index(target))
        elif names:
            self.list_widget.setCurrentRow(0)
        self._update_buttons()

    def current_name(self):
        item = self.list_widget.currentItem()
        return item.text() if item else ""

    def _on_selection_changed(self, text):
        if text:
            self.selected_name = text
        self._update_buttons()

    def _update_buttons(self):
        has_selection = bool(self.current_name())
        for control in (self.bt_edit, self.bt_rename, self.bt_delete):
            control.setEnabled(has_selection)

    def import_script(self, source_path=None):
        if not isinstance(source_path, (str, Path)):
            source_path, _ = QFileDialog.getOpenFileName(
                self, "导入脚本", "", "脚本文件 (*.json5 *.txt)"
            )
        if not source_path:
            return False
        src = Path(source_path)
        if not src.is_file() or src.suffix.lower() not in VALID_SCRIPT_SUFFIXES:
            QMessageBox.warning(self, "导入失败", "请选择有效的 .json5 或 .txt 脚本文件。")
            return False
        dest = self.scripts_dir / src.name
        stem, suffix = src.stem, src.suffix
        index = 2
        while dest.exists() and dest.resolve() != src.resolve():
            dest = self.scripts_dir / f"{stem} ({index}){suffix}"
            index += 1
        try:
            if dest.resolve() != src.resolve():
                shutil.copy2(src, dest)
        except OSError as exc:
            QMessageBox.warning(self, "导入失败", f"无法复制脚本：{exc}")
            return False
        self.selected_name = dest.name
        self.refresh_list(dest.name)
        return True

    def edit_selected(self):
        name = self.current_name()
        if not name:
            return False
        target = self.scripts_dir / name
        if not target.exists():
            QMessageBox.warning(self, "提示", "脚本文件不存在。")
            self.refresh_list("")
            return False
        try:
            open_path_in_os(target)
        except OSError as exc:
            QMessageBox.warning(self, "无法打开", f"打开脚本失败：{exc}")
            return False
        return True

    def rename_selected(self, new_name=None):
        old_name = self.current_name()
        if not old_name:
            return False
        if not isinstance(new_name, str):
            text, accepted = QInputDialog.getText(self, "重命名脚本", "新的脚本名称：", text=old_name)
            if not accepted:
                return False
            new_name = text
        new_name = new_name.strip()
        if not new_name:
            QMessageBox.warning(self, "提示", "文件名不能为空。")
            return False
        if any(sep in new_name for sep in ("/", "\\", ":", "*", "?", '"', "<", ">", "|")):
            QMessageBox.warning(self, "提示", "文件名包含非法字符。")
            return False
        old_path = self.scripts_dir / old_name
        if not any(new_name.lower().endswith(ext) for ext in VALID_SCRIPT_SUFFIXES):
            new_name += old_path.suffix or ".json5"
        if new_name == old_name:
            return True
        new_path = self.scripts_dir / new_name
        if new_path.exists():
            QMessageBox.warning(self, "提示", f"脚本“{new_name}”已存在。")
            return False
        try:
            old_path.rename(new_path)
        except OSError as exc:
            QMessageBox.warning(self, "重命名失败", str(exc))
            return False
        self.selected_name = new_name
        self.refresh_list(new_name)
        return True

    def delete_selected(self, confirm=True):
        name = self.current_name()
        if not name:
            return False
        if confirm:
            answer = QMessageBox.question(
                self, "删除脚本", f"确定删除脚本“{name}”？此操作不可撤销。",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                return False
        target = self.scripts_dir / name
        try:
            if target.exists():
                target.unlink()
        except OSError as exc:
            QMessageBox.warning(self, "删除失败", str(exc))
            return False
        self.selected_name = ""
        self.refresh_list("")
        self.selected_name = self.current_name()
        return True

    def open_folder(self):
        try:
            open_path_in_os(self.scripts_dir)
            return True
        except OSError as exc:
            QMessageBox.warning(self, "无法打开目录", str(exc))
            return False
