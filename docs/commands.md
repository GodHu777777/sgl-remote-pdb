# 命令与排错

[首页](../README.md) · [部署指南](sglang.md)

## 终端命令

| 命令 | 用途 |
| --- | --- |
| `sgl-pdb arm` | 等待下一条满足条件的 TP0 decode |
| `sgl-pdb arm RID` | 只匹配指定的 `req.rid` |
| `sgl-pdb attach` | 进入正在等待或已暂停的 tmux 会话 |
| `sgl-pdb status` | 查看是否存在待命标记与 tmux 会话 |
| `sgl-pdb disarm` | 取消尚未命中的断点 |
| `sgl-pdb demo` | 运行请求 ID 为 `demo` 的 CPU 示例 |

习惯 shell 脚本时也可在仓库里用 `./arm.sh` 或 `./arm.sh RID`。脚本默认使用 `python3`，可以指定 `PYTHON=/path/to/venv/bin/python ./arm.sh`。默认会话名为 `sgl-pdb-4444`，后缀是调试端口。

## PDB 提示符

| 输入 | 作用 |
| --- | --- |
| `ws` / `w` | 仅显示 SGLang 栈帧 / 显示完整调用栈 |
| `u` / `d` | 切到调用方 / 返回被调方，可加帧数 |
| `ctx 6` / `path` | 显示前后各 6 行源码 / 打印当前文件和行号 |
| `p list(locals())` | 只列出当前帧的局部变量名 |
| `a` / `whatis x` | 打印函数参数 / 显示对象类型 |
| `p x` / `pp x` | 打印 / 格式化打印值 |
| `pp locals()` | 打印全部局部值，大对象或张量可能产生大量输出 |
| `ts x` | 列出张量的形状、dtype 和设备，支持张量本身、字典及对象的直接属性 |
| `ts` | 优先检查 `forward_batch`，否则检查当前局部变量 |
| `n` / `s` / `r` | 执行到下一行 / 步入调用 / 执行到当前函数返回 |
| `b` / `b 123` / `cl 1` | 列出断点 / 为当前文件第 123 行设置断点 / 清除编号 1 |
| `c` | 继续。若没有其他断点则关闭会话 |
| `q` | 清除调试断点，恢复 worker 并关闭会话 |
| `ui off` / `ui on` | 切换经典 PDB 输出和带源码的视图 |
| `h 命令名` | 显示命令帮助，如 `h ctx` |

Tab 补全，Shift + Tab 反向选择，↑ / ↓ 浏览输入历史。`RUNNING` 表示仍有普通断点，Ctrl + G 会请求在后续 Python 行事件暂停。执行中的 GPU 内核或阻塞调用不会立即返回。

按 Ctrl + B，放开后按 D，可以分离 tmux。**分离不会恢复已暂停的推理**。通过 `sgl-pdb attach` 重新进入。

## 排查顺序

1. **一直显示 Armed**　查看 `sgl-pdb status`。`pending=True` 表示标记尚未消费。核对 worker 读取的环境变量、插入点和请求 ID，确认请求确实经过 decode。健康检查不会触发断点。
2. **无法连接**　检查 worker 日志中的 `Decode debugger unavailable`。监听只在命中后创建，默认等待约 45 秒。检查端口占用、用户 UID、网络命名空间及 `/proc/net/tcp` 的可读性。客户端连上后，PDB 会一直等待交互。
3. **有标记但没有会话**　先确认没有在调试的请求，使用 `sgl-pdb disarm` 取消待命，再重新 arm。若 `pending=False` 且 tmux 仍在，请先 attach 查看当前状态。
4. **找不到局部变量**　先用 `ws` 查看调用链，通过 `u` 或 `d` 切换帧，再用 `p list(locals())`。Tab 只做静态查找，复杂表达式请直接用 `p`。
5. **路径无法点击**　用 `path` 输出独立行，核对 VS Code 工作区路径和 `SGL_PDB_PATH_MAP`。状态提示在窄终端里会自动缩短。
6. **正在 tmux 里**　从另一个普通 SSH 终端 attach，或在同一 tmux 服务器上运行 `tmux switch-client -t sgl-pdb-4444`。自定义了端口时替换后缀。
