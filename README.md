# Codex Usage Overlay

在 Windows 中文版 Codex 桌面端查看每轮问答和整个会话的 Token 用量。工具通过 Windows UI Automation 定位聊天窗口，用独立浮层显示统计，不修改客户端安装文件。

## 快速开始

本项目使用 Python 3.12（包含 Tkinter）和系统自带的 Windows PowerShell。自动跟随功能按 Windows 应用包目录 `OpenAI.Codex_*` 识别窗口。运行时无需 API Key 或第三方 Python 包。

| 使用方式 | 操作 |
| --- | --- |
| 跟随 Codex 启动和退出 | 在项目目录运行下方 PowerShell 命令 |
| 仅启动一次 | 打开 Codex 会话，双击 `overlay.cmd` |
| 查看完整历史面板 | 双击 `start.cmd`，访问 [本地仪表盘](http://127.0.0.1:18763/)，在终端按 Ctrl+C 停止 |

```powershell
Start-Process pythonw.exe -ArgumentList 'follow_codex.py' -WorkingDirectory $PWD.Path -WindowStyle Hidden
```

跟随模式会保留一个轻量的窗口检测进程。Codex 窗口出现时启动浮层，关闭后退出浮层。切换到其他应用时隐藏。若希望登录 Windows 时自动启动，可在 `shell:startup` 文件夹创建快捷方式，目标设为 pythonw.exe，参数为带双引号的 follow_codex.py 绝对路径。移除快捷方式即可取消下次登录自启。

## 使用浮层

- 输入框下方显示当前会话总量、平均输出速度、缓存命中率和 5 小时额度已用比例。
- 回复操作栏旁显示本轮用量。悬停展开，单击固定，再次单击关闭。滚动时临时隐藏消息标签。
- 在详情里选择「查看近期用量」，悬停热力图查看每天的消耗。选择「最近会话」查看 Token 和额度变化。
- 右键统计栏退出本次浮层。在跟随模式下，关闭并重新打开 Codex 窗口即可恢复。

## 数据与限制

- 只读本机用户目录下的 `.codex/sessions` 和 `.codex/archived_sessions`。按北京时间统计，历史记录缺失会影响总量。缓存命中已计入输入，推理已计入输出。
- 速度按整轮输出除以耗时，包含工具等待。额度为账户快照的百分点变化，可能包含并行任务。星号表示仅覆盖部分区间，横线表示缺少可比较数据。
- 浮层依赖中文控件名称和会话内容匹配。空白聊天、无法唯一匹配的会话或客户端布局更新可能导致标签隐藏。可用独立仪表盘手动选择会话。
- 仪表盘仅监听本机回环地址，但 `/data` 包含问答原文，未设置身份验证。避免端口转发、共享这些数据或提交真实会话日志。

## 开发检查

`python check_overlay.py` 需要 PowerShell 7（pwsh）和打开的可匹配 Codex 会话。它验证窗口样式、动画、悬停和滚动时的隐藏行为。

`python check.py` 需要先启动仪表盘，另需 Playwright Python 包、Microsoft Edge 和当天的会话记录。
