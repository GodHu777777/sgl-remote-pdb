# SGL Remote PDB

**在下一次 SGLang decode 时停住，直接在 VS Code 的远程终端里看请求、调用栈和张量。**

[English quick start](docs/english.md) · [接入 SGLang](docs/sglang.md) · [命令与排错](docs/commands.md)

![CPU 演示，在 run_demo 中检查 req 与 new_accept_len，右上角显示单行命令提示](docs/terminal.svg)

这张图取自无 GPU 演示，省略了连接日志和空行。默认只在 TP0 命中一次，可以限定请求 ID。tmux 顶部右侧显示命令提示，下面的终端保留完整宽度。

- **找代码**　`ws` 只列出 SGLang 栈帧，`u` 和 `d` 切换帧，`ctx 6` 打印附近源码。支持将容器内路径映射到 VS Code Remote SSH 工作区。
- **看变量**　Tab 补全局部变量和对象字段，方向键找回历史输入。`ts batch` 查看直接挂在对象上的张量形状、dtype 和设备。
- **控制暂停**　发请求前运行 `sgl-pdb arm`。`q` 清除断点并恢复 worker。没有启用调试目录时，接入函数直接返回。

## 先跑一个无 GPU 的演示

在同一台 **Linux** 机器上使用同一用户打开两个终端。Mac 用户可通过 VS Code Remote SSH 连接。需要 Python 3.10–3.12、tmux、telnet 客户端和可读的 `/proc/net/tcp`。演示无需安装 SGLang、PyTorch 或模型。

**终端 A**　以下为 Ubuntu / Debian 示例。已有依赖时跳过第一行。

```bash
sudo apt-get install -y tmux telnet python3-venv
git clone https://github.com/GodHu777777/sgl-remote-pdb.git
cd sgl-remote-pdb
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
export SGL_PDB_DIR="$HOME/.cache/sgl-pdb-demo"
export SGL_PDB_PORT=4455
sgl-pdb arm demo
sgl-pdb attach
```

看到 `Armed on TP0` 后，保留这个终端。`arm` 只准备断点，不会调用模型。

**终端 B**　在同一份仓库里运行演示。

```bash
cd sgl-remote-pdb
source .venv/bin/activate
export SGL_PDB_DIR="$HOME/.cache/sgl-pdb-demo"
export SGL_PDB_PORT=4455
sgl-pdb demo
```

回到终端 A，逐行输入以下命令。第二行可以只输入 `p new_acc`，再按 Tab。

```text
p req
p new_accept_len
p list(locals())
ctx 4
q
```

`new_accept_len` 应为 `2`。终端 B 会在退出调试后打印 `Demo complete: 4 tokens`。演示没有 SGLang 栈帧，试用完整调用栈请用 `w`。

## 接入自己的服务

在 **SGLang worker 使用的 Python 环境**里安装本项目。将下列调用插在目标 decode 语句之前，并为 worker 和调试终端设置相同的 `SGL_PDB_DIR` 与 `SGL_PDB_PORT`。首次改源码或更新环境变量后重启对应的调试实例。

```python
from sgl_remote_pdb import decode_debugger

# 放在处理每个 req 的循环中
if (debugger := decode_debugger(req.rid)) is not None:
    debugger.set_trace()
req.update_finish_state(new_accept_len)  # 原有代码，保留一份
```

运行 `sgl-pdb arm`、`sgl-pdb attach`，然后从另一个终端发送自己的推理请求。具体位置、版本差异、启动命令和容器映射见 [部署指南](docs/sglang.md)。

> **仅用于受信任的调试环境。** PDB 可以执行 worker 权限下的 Python 代码，并查看请求内容。监听地址固定为 `127.0.0.1`，通过 Linux 的连接信息检查客户端 UID。请勿公开调试端口、共享登录账户或在生产流量上暂停。多卡任务中，暂停单个 rank 可能使其他 rank 等待或超时。

## 开发与验证

```bash
python -m pip install -e .
python -m unittest discover -s tests -v
```

Linux 终端测试使用独立的 tmux socket、临时目录和动态端口。缺少 Linux、tmux 或 telnet 时，终端测试会跳过。`requirements-tested.txt` 记录了参考环境的三个 Python 依赖版本。模型、CUDA 和 SGLang 由部署环境提供。

本项目的传输层基于 [remote-pdb 2.1.0](https://github.com/ionelmc/python-remote-pdb) 修改，保留其 [BSD-2-Clause 声明](LICENSE.remote-pdb)。控制台使用 [prompt_toolkit](https://github.com/prompt-toolkit/python-prompt-toolkit) 和 [Pygments](https://github.com/pygments/pygments)。
