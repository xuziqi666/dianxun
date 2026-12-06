# 点巡工作台验证记录

版本：`v2.1.0`
日期：2026-12-06

## 结果

完成点巡 `v2.1.0` 升级：基于 Apple Human Interface Guidelines（`apple-design-skill`）全面重构桌面仪器风 UI——推出统一顶部工具栏与居中实时状态胶囊、6 组原生顶部 `QMenuBar`、可拖拽可折叠三栏 `QSplitter`、全量 WCAG AA/AAA 对比度与等宽数据排版、三卡片分组检查器、Liquid Glass 风格深色磨砂悬浮胶囊以及原生无黑角 macOS Pop-Up 下拉菜单与 `QMenu`，并完成目录与历史版本整理、单文件安装包构建和隔离冒烟验证。

## 自动化检查

- `python -m compileall -q UIFunc.py UIWorkbench.py Util Event Recorder Plugin 点巡.py`：通过。
- `python -m unittest discover -s tests -v`：**46 项全部通过**（含原 29 项基线回归 + 16 项 `v2.0.0` 核心引擎用例 + 1 项 `v2.1.0` Apple HIG 菜单栏/分栏折叠/双编码状态胶囊/弹出层样式回归用例，全部使用隔离临时目录）。

## 界面渲染核对

- `python tools/verify_workbench_ui.py --output docs/verification-current --capture-only`：在真实 Windows Qt 窗口中抓取 `v2.1.0` 截图，核对确认主工作台（统一顶部工具栏、居中状态胶囊、三栏分栏与 `⌃⌄` 双箭头下拉框、右侧三卡片检查器一屏完整无滚动条）、变量与切换规则弹窗（分段标签栏与语义对勾主按钮）、深色磨砂悬浮控制胶囊，以及实机弹出的 `QComboBox` 下拉列表与 `QMenu` 菜单均无黑角、无灰框、无文字截断。
- 实测 21/21 组核心文本与控件色彩对比度均 ≥ `4.85:1`（主文字 `16.83:1`、副文字 `8.02:1`、标签 `6.26:1`、悬浮胶囊白字 `16.32:1`），正文 `13px`，最小标注 `11.5px`。

## 打包与冒烟验证

- 打包命令：`pyinstaller --clean --noconfirm 点巡.spec`
- 归档产物：`releases/v2.1.0-Apple风/点巡-v2.1.0-windows-x64.exe`
- 体积：`50,976,798` 字节（约 48.6 MB）
- SHA-256：`CBC6A2229428272C8AFFCDB98B697FCC3B92AF03A28938FD4315B2AD27CFFCD0`
- 隔离冒烟：使用临时 `LOCALAPPDATA` 启动单文件 exe，运行 3.5 秒进程存活稳定、`startup.log` 零报错后正常退出并清理临时目录。

## 证据

- 最新 `v2.1.0` 工作台主界面：[verification-current/workbench-desktop.png](verification-current/workbench-desktop.png)
- 最新 `v2.1.0` 变量与切换规则弹窗：[verification-current/workbench-rules.png](verification-current/workbench-rules.png)
- 最新 `v2.1.0` 悬浮控制胶囊：[verification-current/workbench-floating.png](verification-current/workbench-floating.png)
- 渲染报告：[verification-current/desktop-report.json](verification-current/desktop-report.json)
- 历史版本视觉归档：[versions/v2.0.0-classic/](versions/v2.0.0-classic/)、[versions/v1.0.0/](versions/v1.0.0/)

## 用户数据保护

项目目录中的 `config.ini` 全程 SHA-256 保持 `A3BBAF293FDFA2101A372B2EC8D4666E47CD85EAAE34A244C5C81A23EB88C282`，未被任何测试、抓图或冒烟流程修改。
