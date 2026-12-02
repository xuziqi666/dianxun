# 点巡工作台验证记录

版本：`v2.0.0`
日期：2026-12-02

## 结果

完成点巡 `v2.0.0` 升级：修复多屏角落停止误触、Windows 底层 `SendInput` 与无剪贴板污染输入、钩子卸载、独立目录脚本管理及原子持久化备份恢复；新增变量与五类条件自动切换引擎、相对/等比目标窗口坐标、五类点位动作、拖拽排序、批量编辑、快捷变量切换、运行态行高亮及非阻塞版本更新检查，并完成单文件安装包重新构建与隔离冒烟测试。

## 自动化检查

- `python -m compileall -q UIFunc.py UIWorkbench.py Util Event Recorder Plugin 点巡.py`：通过。
- `python -m unittest discover -s tests -v`：**45 项全部通过**（原 29 项基线回归 + 16 项 `v2.0.0` 新增用例，全部使用隔离临时目录）。
  - 覆盖范围：方案保存/复制/重命名联动规则/导入导出、原子写入与 `.bak` 损坏恢复、多屏负坐标角落停止防误触、五类规则条件与优先级路由、运行中实时变量热切换与未命中自动暂停、按键录入控件与色块预览、未保存修改提醒、拖拽排序与批量编辑、运行态行高亮、相对/等比窗口坐标与缺失窗口自动等待、键盘/滚轮/文本/脚本五类动作、独立目录脚本管理器、`SendInput` Unicode 构造、钩子卸载与版本更新检查。

## 界面渲染核对与实机验证边界

- `python tools/verify_workbench_ui.py --output docs/verification-current --capture-only`：在真实 Windows Qt 窗口中完成隔离启动并抓取最新截图，核对确认主工作台（含右侧一屏完整属性、侧栏快捷变量、多动作条目）、变量与切换规则弹窗（含色块预览与自动换行）、悬浮控制条（含方案与变量双下拉）布局完整无裁切。
- 完整 Win32 真实鼠标/热键注入流程（`python tools/verify_workbench_ui.py --output docs/verification-current`）已扩展包含实时变量热切换点击验证；受自动化终端会话 UIPI 权限限制，建议在解锁状态的本机 PowerShell 中执行复验。

## 打包与冒烟验证

- 打包命令：`pyinstaller --clean --noconfirm 点巡.spec`
- 产物：
  - `dist/点巡.exe`
  - `dist/点巡-v2.0.0-windows-x64.exe`
  - `dist/dianxun-v2.0.0-windows-x64.exe`
- 体积：`50,961,049` 字节（较 `v1.0.0` 缩减约 830 KB）
- SHA-256：`AC18B58C859EB9A113D0F87EA0CF76513D9D8335D21483F610B0F9122AA5B862`
- 隔离冒烟：使用临时 `LOCALAPPDATA` 启动 `dist/点巡.exe`，运行 3.5 秒状态稳定、`startup.log` 零错误后正常退出，临时目录已清理。

## 证据

- 最新工作台主界面：[verification-current/workbench-desktop.png](verification-current/workbench-desktop.png)
- 变量与切换规则弹窗：[verification-current/workbench-rules.png](verification-current/workbench-rules.png)
- 悬浮控制条：[verification-current/workbench-floating.png](verification-current/workbench-floating.png)
- 脚本错误反馈界面：[verification-current/workbench-script-error.png](verification-current/workbench-script-error.png)
- 渲染与打包报告：[verification-current/desktop-report.json](verification-current/desktop-report.json)、[verification-current/packaged-report.json](verification-current/packaged-report.json)

## 用户数据保护

项目目录中的 `config.ini` 全程 SHA-256 保持 `A3BBAF293FDFA2101A372B2EC8D4666E47CD85EAAE34A244C5C81A23EB88C282`，未被任何测试、抓图或冒烟流程修改。
