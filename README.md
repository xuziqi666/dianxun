<div align="center">

# 点巡 (Dianxun)

**面向桌面自动化的多方案连点、变量路由与动作编排工作台**

<br>
<img src="docs/verification-current/workbench-desktop.png" width="86%" alt="点巡 v2.1.0 Apple HIG 主工作台" />
<br><br>

<div>
    <img alt="version" src="https://img.shields.io/badge/version-v2.1.0-0066cc">
    <img alt="platform" src="https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-blueviolet">
    <img alt="python" src="https://img.shields.io/badge/python-%3E%3D%203.10-green">
    <img alt="license" src="https://img.shields.io/badge/license-MIT-blue">
</div>

<br>

[简体中文](README.md) | [English](README_en-US.md) | [更新日志](Changelog.md) | [验证记录](docs/WORKBENCH_VERIFICATION.md)

</div>

---

## 核心特性

### 0. v2.1.0 全新 Apple HIG 桌面仪器界面
* **统一顶部工具栏 + 居中实时状态胶囊**：移除底部运行栏，将「运行状态胶囊」（符号 `●/▶/⏸/▲` + 色彩 + 边框双编码）与「停止 / 开始运行」移至顶部工具栏，右上角保留单一苹果钴蓝主操作按钮（`#0066CC`），窗口拖至屏幕底边外也随时可控。
* **原生菜单栏与可折叠三栏分栏**：内置 6 组顶部菜单（`文件 / 编辑 / 方案 / 运行 / 视图 / 帮助`），三栏支持 1px 细分割拖拽及一键折叠侧边栏（`Ctrl+Alt+S`）与检查器（`Ctrl+Alt+I`）。
* **全量 WCAG AA/AAA 高可读性体系**：正文提升至 `13px`，消除 8–10px 超小微字与低对比浅灰，21/21 组文本与控件色彩均达 WCAG AA/AAA；坐标、编号与间隔统一使用等宽字体；检查器拆分为三张白底圆角卡片，1240×790 首屏全量展示无滚动条。
* **原生 macOS Pop-Up 下拉菜单 & Liquid Glass 深色悬浮胶囊**：全软件下拉框升级为 `⌃⌄` 双箭头按钮与透明柔和阴影弹窗（零黑角、圆角蓝条 + 当前项左侧对勾 `✓`）；悬浮控制条进化为深炭灰磨砂 HUD 胶囊，在亮色网页或深色游戏窗口上方均清晰醒目。

### 1. 多方案工作台与可靠存储
* **多方案管理**：支持新建、**复制**、重命名、导入/导出多个自动化方案，每个方案可绑定专属全局切换快捷键（如 `Ctrl+1`）。
* **高效编辑**：支持点位**鼠标拖拽排序**、右侧坐标旁**一键准星重采**、**全部启用/停用**、**批量修改间隔与拟真参数**、以及 `Ctrl+Z` 多步撤销。
* **原子持久化与自动恢复**：方案、变量与切换规则统一保存在 `profiles.json5`（临时文件 + `os.replace` 原子写入），自动保留 `.bak` 备份并在主文件损坏时自动恢复，同时兼容迁移旧版 `config.ini`。
* **运行态可视化**：运行期间实时高亮当前正在执行的点位行，支持启动倒计时、按轮数/点击数/时长及组合条件结束、暂停（不计入运行时长）、主屏左上角紧急停止（多屏负坐标不误触）。

### 2. 五类动作混合编排
单个方案内不再局限于鼠标点击，可自由混排 5 种动作类型：
* **鼠标点击**：左/右/中键单击与双击，支持随机间隔区间、**随机像素偏移 (`jitter_px`)** 和 **按下保持时长 (`hold_ms`)**。
* **键盘按键**：单键与组合键（如 `Ctrl+Enter`、`F5`），点击输入框即可直接按键盘录入，异常中断时自动释放所有修饰键。
* **鼠标滚轮**：支持指定坐标、向上/向下方向与滚动步数。
* **文本输入**：Windows 端基于 `SendInput` + `KEYEVENTF_UNICODE` 直接输入中英文与换行，**不覆盖系统剪贴板**。
* **运行脚本**：单步调用 `scripts/` 目录下的录制脚本（JSON5/TXT），打通多点连点与脚本录制体系。

### 3. 相对窗口坐标与窗口锚定
* 支持三种坐标系：**屏幕坐标**、**窗口相对坐标**、**窗口等比缩放**。
* 一键 **“拾取目标窗口”** 自动记录目标窗口标题、进程名与基准客户区尺寸；目标窗口被拖动或缩放后仍能精准命中。
* 运行期间若目标窗口最小化或暂时关闭，自动进入“等待目标窗口…”暂停状态，窗口恢复后自动续跑。

### 4. 变量系统与条件自动切换引擎
* **自定义变量与快捷切换**：支持给变量配置候选值预设（如 `场景: 日常, 副本, 挂机`）和全局轮换快捷键（如 `Ctrl+Alt+1`）；可通过左侧快捷变量卡片、悬浮控制条下拉框或快捷键随时切换，**运行中实时生效**。
* **五类触发条件**：支持按 **变量**（文本/数值比较）、**前台窗口标题**（包含/等于/正则）、**前台进程名**、**时间段**（支持跨夜如 `22:00-06:00`）、**屏幕像素色值**（带 RGB 容差、色块预览与一键屏幕取色）配置多条有序规则。
* **运行时热切换**：开启“按规则切换”后，条件变化时无需停止任务即可自动热切换至目标方案，并支持规则级**间隔倍率**、**X/Y 坐标偏移**覆盖及**未命中规则时自动暂停等待**。

<div align="center">
  <img src="docs/verification-current/workbench-rules.png" width="76%" alt="变量与自动切换规则" />
  <br><br>
  <img src="docs/verification-current/workbench-floating.png" width="76%" alt="悬浮控制条（支持方案与变量快捷切换）" />
</div>

### 5. 悬浮控制与脚本录制
* **自适应悬浮控制条**：置顶精简小窗，支持直接下拉切换方案与场景变量、一键启停与实时状态展示。
* **脚本录制与独立管理**：支持鼠标/键盘操作录制与循环重放，内置跨环境一致的**脚本管理器**（导入、外部编辑、安全重命名、删除、打开目录）；脚本出错时精确定位到具体动作路径（如 `scripts[1].events[1]`）并自动恢复界面状态。
* **版本更新检查**：支持启动时后台静默检查 GitHub Releases 最新版本（断网静默跳过，不阻塞离线启动），也可在设置页手动“检查更新”，发现新版本时在顶栏温和提示并可一键打开下载页。

---

## 目录

- [下载与安装](#下载与安装)
- [快速上手](#快速上手)
- [默认快捷键](#默认快捷键)
- [命令行模式与脚本语法](#命令行模式与脚本语法)
- [测试与验证](#测试与验证)
- [开源贡献](#开源贡献)

---

## 下载与安装

### 方式一：直接下载 Windows 可执行文件（推荐）
前往本仓库 [Releases](https://github.com/xuziqi666/dianxun/releases) 页面下载最新 `v2.1.0` 版本：
* `点巡-v2.1.0-windows-x64.exe`（或 `dianxun-v2.1.0-windows-x64.exe`），双击即可运行，无需安装 Python。
* Windows 打包版会将配置、方案、脚本和日志保存在 `%LOCALAPPDATA%\点巡`；源码运行则保存在项目根目录。
* 从 `v2.0.0` 升级至 `v2.1.0` 完全兼容现有方案、变量与规则，启动后会自动发现新版本提示。

### 方式二：从源码运行或自行打包

**环境要求**：Python 3.10+

```bash
# 1. 安装依赖
# Windows
pip install -r requirements-windows.txt
# Linux / macOS
pip3 install -r requirements-universal.txt

# 2. 直接启动工作台
python 点巡.py

# 3. 打包单文件可执行程序（可选）
pip install pyinstaller
# Windows
pyinstaller --clean --noconfirm 点巡.spec
# Linux X11
pyinstaller -F -w --add-data "./assets:assets" --hidden-import "pynput.keyboard._xorg" --hidden-import "pynput.mouse._xorg" 点巡.py
# Linux Wayland
pyinstaller -F -w --add-data "./assets:assets" --hidden-import "pynput.keyboard._uinput" --hidden-import "pynput.mouse._uinput" 点巡.py
# macOS
pyinstaller -F -w --add-data "./assets:assets" --hidden-import "pynput.keyboard._darwin" --hidden-import "pynput.mouse._darwin" 点巡.py
```

打包完成后可在 `dist/点巡.exe` 找到生成的可执行文件。

---

## 快速上手

1. **创建与编辑方案**：在左侧点击 `+` 新建方案（或通过顶栏方案标题旁 `…` 复制/重命名方案），点击 `添加点位 F4` 在屏幕上选取坐标，或从 `更多动作` 菜单添加键盘按键、鼠标滚轮、文本输入、运行脚本等动作。
2. **调整属性与排序**：选中动作后在右侧分组检查器中编辑动作类型、坐标（可点旁侧准星一键重采）、间隔、随机偏移与按下时长；直接拖动列表行即可调整顺序。
3. **绑定目标窗口（可选）**：在执行选项栏将坐标系切换为 `窗口相对坐标` 或 `窗口等比缩放`，点击 `拾取目标窗口` 绑定目标软件。
4. **配置变量与自动切换（可选）**：点击左侧 `变量与切换规则`，添加变量及候选值（如 `场景 = 日常, 副本, 挂机`），按变量、窗口、时段或屏幕颜色设置规则，勾选 `按规则切换` 后即可在运行中自动热切换方案。
5. **开始运行与专注视野**：点击顶部工具栏右上角 `开始运行 F7`（或按 `F7`）启动/暂停，`F8` 立即停止；点击顶栏 `悬浮` 可切入深色悬浮控制胶囊，按 `Ctrl+Alt+S` / `Ctrl+Alt+I` 可一键折叠侧边栏与检查器；默认开启主屏左上角紧急停止保护。

---

## 默认快捷键

所有全局快捷键均可在左侧 `运行与快捷键设置`（或顶部菜单 `运行 → 运行与快捷键设置…`）中自定义，方案切换键与变量轮换键可在 `变量与切换规则` 中直接按键录入：

| 快捷键 | 功能说明 |
| :--- | :--- |
| `F4` | 连续采点（单击屏幕逐个添加，按 `Esc` 结束） |
| `F7` | 自动点击：开始 / 暂停 / 继续 |
| `F8` | 自动点击：立即停止 |
| `F10` | 脚本录制：开始 / 暂停 / 继续 |
| `F6` | 脚本运行：启动 / 暂停 / 继续 |
| `F9` | 脚本运行/录制：停止并保存 |
| `Ctrl+S` / `Ctrl+Z` / `Delete` | 保存方案 / 撤销编辑 / 删除选中点位 |
| `Ctrl+Alt+S` / `Ctrl+Alt+I` | 显示或隐藏左侧边栏 / 右侧检查器 |
| 自定义（如 `Ctrl+1`） | 空闲时一键切换到指定方案 |
| 自定义（如 `Ctrl+Alt+1`） | 空闲或运行中轮换变量候选值并实时触发热切换 |

> **提示**：在 Windows 下如需操作管理员权限运行的目标程序，请右键以管理员身份运行点巡；macOS 需在“辅助功能”中授权。

---

## 命令行模式与脚本语法

### 命令行运行脚本
```bash
# 运行指定脚本 1 次（运行期间按 F9 终止）
./点巡.exe scripts/example.json5

# 运行指定脚本 3 次（0 表示无限循环）
./点巡.exe scripts/example.json5 --runtimes 3
```

### JSON5 脚本格式示例
脚本采用 `json5` 格式（支持 `//` 注释），兼容旧版数组格式，并支持 `sequence`、`if`（插件条件判断）、`goto`、`subroutine`（子脚本调用）等结构：

```json5
{
  scripts: [
    // 等待 3000ms 后在相对坐标处按下鼠标右键（[-1, -1] 表示鼠标当前位置）
    {type: "event", event_type: "EM", delay: 3000, action_type: "mouse right down", action: ["0.05208%", "0.1852%"]},
    {type: "event", event_type: "EM", delay: 50, action_type: "mouse right up", action: [-1, -1]},
    // 按下并抬起 F 键
    {type: "event", event_type: "EK", delay: 1000, action_type: "key down", action: [70, "F", 0]},
    {type: "event", event_type: "EK", delay: 50, action_type: "key up", action: [70, "F", 0]},
    // 直接输入 Unicode 文本（Windows 端不覆盖剪贴板）
    {type: "event", event_type: "EX", delay: 100, action_type: "input", action: "你好 点巡"}
  ]
}
```

---

## 测试与验证

```bash
# 编译检查
python -m compileall -q UIFunc.py UIWorkbench.py Util Event Recorder Plugin 点巡.py

# 单元测试（隔离临时数据目录，不修改本地配置）
python -m unittest discover -s tests -v

# 桌面 UI 截图渲染检查（无需输入注入）
python tools/verify_workbench_ui.py --output docs/verification-current --capture-only

# 完整 Windows 桌面真实输入验证（在解锁状态的本机 PowerShell 中运行）
python tools/verify_workbench_ui.py --output docs/verification-current
```

详细验证记录见 [docs/WORKBENCH_VERIFICATION.md](docs/WORKBENCH_VERIFICATION.md)。

---

## 开源贡献

欢迎提交 Issue 或 Pull Request 参与改进点巡。本项目基于 MIT 协议开源，详见 [LICENSE](LICENSE)。
