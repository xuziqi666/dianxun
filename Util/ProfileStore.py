"""Atomic storage and state management for profiles, variables, presets, and scene rules."""
import copy
import os
from pathlib import Path
import shutil
import tempfile
from typing import Dict, List, Tuple

import json5
from PySide6.QtCore import QSettings

from Util.Profiles import boolean, normalize_hotkey, normalize_profile
from Util.Rules import normalize_rules, normalize_variables


STORE_FILENAME = "profiles.json5"
STORE_BACKUP = "profiles.json5.bak"


def normalize_variable_presets(data) -> Dict[str, List[str]]:
    if not data:
        return {}
    if not isinstance(data, dict):
        raise ValueError("变量候选值集合需要是一个对象")
    result: Dict[str, List[str]] = {}
    for key, values in data.items():
        if not isinstance(key, str) or not key.strip():
            continue
        if isinstance(values, str):
            items = [part.strip() for part in values.replace("，", ",").split(",") if part.strip()]
        elif isinstance(values, list):
            items = [str(item).strip() for item in values if str(item).strip()]
        else:
            raise ValueError(f"变量“{key}”的候选值需要是数组或逗号分隔字符串")
        deduped = list(dict.fromkeys(items))
        if deduped:
            result[key.strip()] = deduped
    return result


def normalize_variable_hotkeys(data) -> Dict[str, str]:
    if not data:
        return {}
    if not isinstance(data, dict):
        raise ValueError("变量快捷键集合需要是一个对象")
    result: Dict[str, str] = {}
    for key, hotkey in data.items():
        if not isinstance(key, str) or not key.strip():
            continue
        clean_hk = normalize_hotkey(hotkey)
        if clean_hk:
            result[key.strip()] = clean_hk
    return result


def atomic_write_text(path: Path, content: str, keep_backup: bool = True):
    path.parent.mkdir(parents=True, exist_ok=True)
    if keep_backup and path.exists():
        backup = path.with_name(path.name + ".bak")
        try:
            shutil.copy2(path, backup)
        except OSError:
            pass
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(str(temp_path), str(path))
    except Exception:
        try:
            if temp_path.exists():
                temp_path.unlink()
        except OSError:
            pass
        raise


class ProfileStore:
    def __init__(self, data_dir: Path, config: QSettings):
        self.data_dir = Path(data_dir)
        self.config = config
        self.store_path = self.data_dir / STORE_FILENAME
        self.backup_path = self.data_dir / STORE_BACKUP
        self.profiles: Dict[str, dict] = {}
        self.active_name: str = "默认方案"
        self.variables: Dict[str, str] = {}
        self.variable_presets: Dict[str, List[str]] = {}
        self.variable_hotkeys: Dict[str, str] = {}
        self.rules: List[dict] = []
        self.auto_switch: bool = False
        self.pause_when_unmatched: bool = False
        self.load_errors: List[str] = []
        self._history: List[dict] = []

    def load(self):
        self.profiles = {}
        self.variables = {}
        self.variable_presets = {}
        self.variable_hotkeys = {}
        self.rules = []
        self.auto_switch = False
        self.pause_when_unmatched = False
        self.load_errors = []

        loaded_from_store = False
        for candidate, label in ((self.store_path, "方案文件"), (self.backup_path, "备份方案文件")):
            if not candidate.exists():
                continue
            try:
                raw = json5.loads(candidate.read_text(encoding="utf-8-sig"))
                self._apply_bundle(raw)
                loaded_from_store = True
                if candidate == self.backup_path:
                    self.load_errors.append("主方案文件损坏，已从备份自动恢复。")
                break
            except (OSError, ValueError, TypeError) as exc:
                self.load_errors.append(f"读取{label}失败：{exc}")

        if not loaded_from_store:
            self._load_legacy_ini()

        if not self.profiles:
            self.profiles["默认方案"] = normalize_profile({})
        if self.active_name not in self.profiles:
            self.active_name = next(iter(self.profiles))

    def _apply_bundle(self, raw):
        if not isinstance(raw, dict):
            raise ValueError("存储格式需要是一个对象")
        profiles_data = raw.get("profiles", {})
        if not isinstance(profiles_data, dict):
            raise ValueError("profiles 需要是一个对象")
        parsed_profiles = {}
        for name, profile in profiles_data.items():
            if not isinstance(name, str) or not name.strip():
                raise ValueError("方案名称不能为空")
            parsed_profiles[name.strip()] = normalize_profile(profile)
        if not parsed_profiles:
            raise ValueError("方案集合为空")
        self.profiles = parsed_profiles
        requested = raw.get("active_profile", "")
        self.active_name = requested if requested in self.profiles else next(iter(self.profiles))
        self.variables = normalize_variables(raw.get("variables", {}))
        self.variable_presets = {
            k: v for k, v in normalize_variable_presets(raw.get("variable_presets", {})).items()
            if k in self.variables
        }
        self.variable_hotkeys = {
            k: v for k, v in normalize_variable_hotkeys(raw.get("variable_hotkeys", {})).items()
            if k in self.variables
        }
        self.rules = normalize_rules(raw.get("rules", []))
        self.auto_switch = boolean(raw.get("auto_switch", False), "自动切换方案")
        self.pause_when_unmatched = boolean(raw.get("pause_when_unmatched", False), "未命中时暂停")

    def _load_legacy_ini(self):
        raw = self.config.value("Config/MultiClickProfiles", "")
        try:
            loaded = json5.loads(raw) if raw else {}
            if not isinstance(loaded, dict):
                raise ValueError("方案集合需要是一个对象")
            for name, profile in loaded.items():
                if not isinstance(name, str) or not name.strip():
                    raise ValueError("方案名称不能为空")
                self.profiles[name] = normalize_profile(profile)
        except (ValueError, TypeError) as exc:
            self.load_errors.append(f"读取本地方案失败：{exc}；原配置已保留。")
        if not self.profiles:
            try:
                points = json5.loads(self.config.value("Config/MultiClickPoints", "[]"))
                legacy = {
                    "mode": self.config.value("Config/MultiClickMode", "Sequential"),
                    "countdown": self.config.value("Config/MultiClickCountdown", 3),
                    "max_duration": self.config.value("Config/MultiClickMaxDuration", 0),
                    "max_clicks": self.config.value("Config/MultiClickMaxClicks", 0),
                    "max_rounds": self.config.value("Config/MultiClickMaxRounds", 0),
                    "corner_stop": self.config.value("Config/MultiClickCornerStop", True),
                    "points": points,
                }
                self.profiles["默认方案"] = normalize_profile(legacy)
            except (ValueError, TypeError) as exc:
                self.load_errors.append(f"读取旧点位失败：{exc}；原配置已保留。")
                self.profiles["默认方案"] = normalize_profile({})
        requested = self.config.value("Config/MultiClickProfile", "默认方案")
        self.active_name = requested if requested in self.profiles else next(iter(self.profiles))

    def to_bundle(self) -> dict:
        return {
            "version": 3,
            "active_profile": self.active_name,
            "profiles": copy.deepcopy(self.profiles),
            "variables": copy.deepcopy(self.variables),
            "variable_presets": copy.deepcopy(self.variable_presets),
            "variable_hotkeys": copy.deepcopy(self.variable_hotkeys),
            "rules": copy.deepcopy(self.rules),
            "auto_switch": bool(self.auto_switch),
            "pause_when_unmatched": bool(self.pause_when_unmatched),
        }

    def save(self) -> Tuple[bool, str]:
        try:
            payload = json5.dumps(self.to_bundle(), ensure_ascii=False, indent=2)
            atomic_write_text(self.store_path, payload, keep_backup=True)
        except (OSError, ValueError, TypeError) as exc:
            return False, f"无法写入 {STORE_FILENAME}：{exc}"

        # Mirror profiles to config.ini for backward compatibility with older versions/tools.
        self.config.setValue("Config/MultiClickProfiles", json5.dumps(self.profiles, ensure_ascii=False))
        self.config.setValue("Config/MultiClickProfile", self.active_name)
        profile = self.current()
        for name, key in (("mode", "Mode"), ("countdown", "Countdown"), ("max_duration", "MaxDuration"),
                          ("max_clicks", "MaxClicks"), ("max_rounds", "MaxRounds"), ("corner_stop", "CornerStop")):
            self.config.setValue(f"Config/MultiClick{key}", profile[name])
        self.config.setValue("Config/MultiClickPoints", json5.dumps(profile["points"], ensure_ascii=False))
        self.config.sync()
        if self.config.status() != QSettings.NoError:
            return False, "无法写入 config.ini，请检查目录是否可写。"
        return True, ""

    def current(self) -> dict:
        return self.profiles[self.active_name]

    def unique_name(self, base: str, suffix: str = "") -> str:
        stem = f"{base.strip()}{suffix}".strip() or "方案"
        if stem not in self.profiles:
            return stem
        index = 2
        while f"{stem} ({index})" in self.profiles:
            index += 1
        return f"{stem} ({index})"

    def duplicate_current(self) -> str:
        new_name = self.unique_name(self.active_name, " 副本")
        cloned = copy.deepcopy(self.current())
        cloned["switch_hotkey"] = ""
        self.profiles[new_name] = normalize_profile(cloned)
        self.active_name = new_name
        self._history.clear()
        return new_name

    def rename_current(self, new_name: str):
        old_name = self.active_name
        self.profiles = {
            new_name if key == old_name else key: value
            for key, value in self.profiles.items()
        }
        self.active_name = new_name
        for rule in self.rules:
            if rule.get("target_profile") == old_name:
                rule["target_profile"] = new_name

    def delete_current(self) -> str:
        removed = self.active_name
        self.profiles.pop(removed, None)
        if not self.profiles:
            self.profiles["默认方案"] = normalize_profile({})
        self.active_name = next(iter(self.profiles))
        self._history.clear()
        return removed

    def cycle_variable(self, name: str):
        presets = self.variable_presets.get(name)
        if not presets:
            return None
        current = self.variables.get(name, "")
        try:
            next_index = (presets.index(current) + 1) % len(presets)
        except ValueError:
            next_index = 0
        next_value = presets[next_index]
        self.variables[name] = next_value
        return next_value

    def push_undo(self, profile_snapshot: dict):
        self._history.append(copy.deepcopy(profile_snapshot))
        self._history = self._history[-30:]

    def can_undo(self) -> bool:
        return bool(self._history)

    def pop_undo(self) -> dict:
        return self._history.pop()

    def clear_undo(self):
        self._history.clear()
