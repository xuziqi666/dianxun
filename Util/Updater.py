"""Lightweight asynchronous version checker backed by GitHub Releases."""
from dataclasses import dataclass
import json
import re
from typing import Optional, Tuple
import urllib.error
import urllib.request

from PySide6.QtCore import QThread, Signal
from loguru import logger


APP_VERSION = "2.1.0"
GITHUB_REPO = "xuziqi666/dianxun"
LATEST_RELEASE_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
RELEASES_PAGE_URL = f"https://github.com/{GITHUB_REPO}/releases"

_VERSION_RE = re.compile(r"^\s*v?(\d+(?:\.\d+)*)(?:[-.](.+))?\s*$", re.IGNORECASE)


@dataclass(frozen=True)
class UpdateInfo:
    version: str
    tag_name: str
    release_url: str
    download_url: str
    notes: str = ""
    published_at: str = ""


def parse_version(text: str) -> Tuple[Tuple[int, ...], int, str]:
    """Parse semantic version into comparable (numeric_tuple, release_rank, prerelease).

    A final release (e.g. '2.0.0') ranks higher than a prerelease ('2.0.0-beta1').
    """
    if not isinstance(text, str):
        raise ValueError("版本号需要为字符串")
    match = _VERSION_RE.fullmatch(text)
    if not match:
        raise ValueError(f"无效的版本号：{text}")
    nums = tuple(int(part) for part in match.group(1).split("."))
    # Normalize length to at least 3 segments (major, minor, patch)
    while len(nums) < 3:
        nums = nums + (0,)
    prerelease = (match.group(2) or "").strip().lower()
    release_rank = 0 if prerelease else 1
    return nums, release_rank, prerelease


def is_newer_version(remote_version: str, current_version: str = APP_VERSION) -> bool:
    try:
        return parse_version(remote_version) > parse_version(current_version)
    except ValueError:
        return False


def _safe_http_url(url: str, fallback: str = RELEASES_PAGE_URL) -> str:
    text = str(url or "").strip()
    if text.startswith(("https://", "http://")):
        return text
    return fallback


def parse_release_info(payload: dict) -> UpdateInfo:
    if not isinstance(payload, dict):
        raise ValueError("更新响应格式无效")
    tag = str(payload.get("tag_name") or payload.get("version") or "").strip()
    if not tag:
        raise ValueError("更新响应缺少版本号")
    # Validate version format early
    parse_version(tag)
    clean_version = tag[1:] if tag.lower().startswith("v") else tag
    release_url = _safe_http_url(payload.get("html_url") or payload.get("url") or RELEASES_PAGE_URL)
    download_url = _safe_http_url(payload.get("download_url") or "", fallback=release_url)

    assets = payload.get("assets")
    if isinstance(assets, list):
        exe_candidates = []
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            name = str(asset.get("name") or "").lower()
            dl = str(asset.get("browser_download_url") or "").strip()
            if name.endswith(".exe") and dl.startswith(("https://", "http://")):
                exe_candidates.append((name, dl))
        if exe_candidates:
            # Prefer ASCII or Chinese x64 executable
            preferred = next((dl for name, dl in exe_candidates if "x64" in name or "win" in name), exe_candidates[0][1])
            download_url = preferred

    notes = str(payload.get("body") or payload.get("notes") or "").strip()
    published_at = str(payload.get("published_at") or "").strip()
    return UpdateInfo(
        version=clean_version,
        tag_name=tag if tag.lower().startswith("v") else f"v{clean_version}",
        release_url=release_url,
        download_url=download_url,
        notes=notes,
        published_at=published_at,
    )


def fetch_latest_release(api_url: str = LATEST_RELEASE_API, timeout: float = 4.0) -> UpdateInfo:
    req = urllib.request.Request(
        api_url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"Dianxun/{APP_VERSION}",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    return parse_release_info(json.loads(raw))


class UpdateCheckThread(QThread):
    """Background worker that checks for updates without blocking the UI."""
    checked = Signal(object, str)

    def __init__(self, api_url: str = LATEST_RELEASE_API, current_version: str = APP_VERSION,
                 timeout: float = 4.0, parent=None):
        super().__init__(parent)
        self.api_url = api_url or LATEST_RELEASE_API
        self.current_version = current_version
        self.timeout = timeout

    def run(self):
        try:
            info = fetch_latest_release(self.api_url, timeout=self.timeout)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                self.checked.emit(None, "尚未找到公开的 Release 版本（或仓库为私有）")
            else:
                self.checked.emit(None, f"更新服务器返回 HTTP {exc.code}")
            return
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            logger.debug(f"Update check skipped/offline: {exc}")
            self.checked.emit(None, "无法连接到更新服务器，请检查网络连接")
            return
        except (ValueError, TypeError) as exc:
            logger.debug(f"Update response invalid: {exc}")
            self.checked.emit(None, f"更新信息解析失败：{exc}")
            return
        self.checked.emit(info, "")
