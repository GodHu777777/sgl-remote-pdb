# 在 SGLang 中部署

[返回首页](../README.md) · [命令与排错](commands.md)

先用独立的开发实例验证。下面沿用 SGLang 1.0.0 代码树中 `batch_result_processor.py` 的 decode 路径。不同分支的源码目录、参数名和辅助函数可能不同，以实际运行的 Python 环境为准。

## 1. 确认进程能导入调试器

在已有 SGLang 环境中，从本项目的根目录安装。使用启动服务的 Python，避免仅将包安装在另一个终端的虚拟环境中。

```bash
python -m pip install .
python -c 'import sys, sglang, sgl_remote_pdb; print(sys.executable, sglang.__file__, sgl_remote_pdb.__file__, sep="\n")'
python -c 'from sglang.srt.runtime_context import get_parallel; from sglang.srt.constants import is_health_check_request'
```

调试器按需导入交互界面。普通导入无需加载 PyTorch。使用 `ts` 时才需要当前 worker 里的 PyTorch。

## 2. 插入断点

从实际导入的包中定位目标调用。

```bash
SGL_ROOT=$(python -c 'import sglang, pathlib; print(pathlib.Path(sglang.__file__).parent)')
grep -n -C 4 'req.update_finish_state(new_accept_len)' \
  "$SGL_ROOT/srt/managers/scheduler_components/batch_result_processor.py"
```

在文件顶部导入函数。

```python
from sgl_remote_pdb import decode_debugger
```

在 `process_batch_result_decode` 处理每个请求的循环中，等 `new_accept_len` 算好后，在原有的 `req.update_finish_state(...)` 前面插入两行。保持和原有调用相同的缩进。

```python
if (debugger := decode_debugger(req.rid)) is not None:
    debugger.set_trace()
req.update_finish_state(new_accept_len)
```

保留 `set_trace()` 在业务代码这一层，PDB 就会停在下一条可执行语句。行号会随分支和改动变化。如果你使用的是已经插过旧版断点的文件，替换旧的导入和调用，避免重复触发。

若第 1 步的两个 SGLang 辅助函数在你的版本中不存在，可以显式提供当前 rank 和健康检查标记。以下是接入模板，`tp_rank` 和 `is_health_request` 要替换为你的调度器提供的整数与布尔值。

```python
debugger = decode_debugger(req.rid, tp_rank=tp_rank, health_check=is_health_request)
if debugger is not None:
    debugger.set_trace()
```

## 3. 在启动服务之前配置环境

同一 Linux 用户、同一网络命名空间、相同的目录和端口是默认连接条件。推荐先用一张空闲 GPU。目录位于该用户自己的路径下，由 `arm` 自动创建。已有目录必须归当前用户所有，且不给组和其他用户访问权限。

```bash
export SGL_PDB_DIR="$HOME/.cache/sgl-pdb-dev"
export SGL_PDB_PORT=4444
```

保留现有模型启动参数即可。以下示例需要先将 `MODEL_PATH` 设置为实际权重目录。

```bash
python -m sglang.launch_server \
  --model-path "$MODEL_PATH" \
  --host 127.0.0.1 --port 30000 --tp 1
```

如果使用 systemd，请把调试环境变量配到启动服务的进程中。在 SSH shell 里临时 export 不会更新已经运行的 worker。若运行在容器里，最简单的方式是把安装、启动、arm 和 tmux 都放在同一容器的同一用户下。

## 4. 选择下一条请求

确认服务已启动。在另一个已安装调试器的终端里运行以下命令。

```bash
export SGL_PDB_DIR="$HOME/.cache/sgl-pdb-dev"
export SGL_PDB_PORT=4444
sgl-pdb arm
sgl-pdb attach
```

从第三个终端发送自己的请求。下面的例子适用于上面的 HTTP 端口与文本生成模型。

```bash
curl --noproxy '*' -sS http://127.0.0.1:30000/generate \
  -H 'Content-Type: application/json' \
  -d '{"text":"Explain how a queue works.","sampling_params":{"max_new_tokens":32}}'
```

暂停时 HTTP 请求会等待。从 PDB 输入 `p req.rid`、`p new_accept_len`、`ws`，最后输入 `q` 恢复。需要再次暂停时重新 arm，无需为每次请求重启服务。

要精确调试某条请求，使用 `sgl-pdb arm my-request-id` 替代无参数的 arm。匹配对象是 **worker 里的 `req.rid`**，需先确认请求链路确实会传递该值。不同服务实例应选择不同端口。此工具仅按 TP rank 筛选，多副本共享目录时会争用同一个标记。

## 5. VS Code 路径映射

如果代码在容器内是 `/app/python`，而 Remote SSH 工作区对应 `/srv/sglang/python`，启动 worker 前设置以下变量。

```bash
export SGL_PDB_PATH_MAP='/app/python=/srv/sglang/python'
```

多个映射用分号分隔，按第一个匹配的绝对目录前缀生效。`path`、`ctx` 和 `ws` 输出工作区的 `文件:行号`。macOS 可在 VS Code 终端尝试 Cmd + 单击，Linux 和 Windows 可用 Ctrl + 单击。设置文件断点时会反向解析路径。映射不会同步文件，两侧源码需要一致。

## 恢复原环境

若仍在等待，运行 `sgl-pdb disarm`。已进入 PDB 时输入 `q`。移除接入的 import 与两行调试代码，取消对应环境变量，再重启调试实例。如不再使用，可在对应 Python 环境执行 `python -m pip uninstall sgl-remote-pdb`。
