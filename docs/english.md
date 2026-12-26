# SGL Remote PDB

[中文首页](../README.md) · [Deployment notes in Chinese](sglang.md)

Arm a one-shot breakpoint in the SGLang decode loop. Inspect locals, follow source links and complete expressions in a single tmux pane. The command reference stays at the top right.

![The CPU demo stops in run_demo and inspects req and new_accept_len](terminal.svg)

## Try it without a GPU

On a Linux host, use two terminals under the same user. You need Python 3.10–3.12, tmux, a telnet client and readable `/proc/net/tcp`. From macOS, connect to that host via SSH or VS Code Remote SSH.

```bash
# Ubuntu / Debian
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

In the second terminal, start from the same repository root.

```bash
source .venv/bin/activate
export SGL_PDB_DIR="$HOME/.cache/sgl-pdb-demo"
export SGL_PDB_PORT=4455
sgl-pdb demo
```

In the first terminal, try `p req`, type `p new_acc` and press Tab, then Enter. You should see `2`. Type `q` to finish. The demo returns four tokens and has no SGLang frames.

## Connect an SGLang worker

1. Install this checkout with `python -m pip install .` in the Python environment that starts the worker. Set `SGL_PDB_DIR` to a private absolute directory owned by that user (mode 0700). Use the same directory and port in the worker and CLI shells. The default debug port is 4444. Use a separate directory and port for each instance.
2. Import `from sgl_remote_pdb import decode_debugger` in the decode result processor. In the SGLang 1.0.0 tree used here, the function is `process_batch_result_decode` in `srt/managers/scheduler_components/batch_result_processor.py`. Insert the following two lines immediately before the existing `req.update_finish_state(new_accept_len)` call.

```python
if (debugger := decode_debugger(req.rid)) is not None:
    debugger.set_trace()
```

3. Restart the debug worker. Run `sgl-pdb arm`, then `sgl-pdb attach`. Send your own inference request from another terminal. To match a specific worker request ID, use `sgl-pdb arm RID`. Use `sgl-pdb status` to inspect the pending marker and `sgl-pdb disarm` to cancel it before it fires.

The default hook uses `sglang.srt.runtime_context.get_parallel().tp_rank` and `sglang.srt.constants.is_health_check_request(rid)`. For a different source layout, supply the correct values explicitly with `decode_debugger(req.rid, tp_rank=rank, health_check=is_health)`. For a container, run the CLI inside the same container and set `SGL_PDB_PATH_MAP='/app/python=/srv/sglang/python'` in the worker environment to map source links to your editor.

## At the prompt

| Input | Result |
| --- | --- |
| `ws` / `w` | SGLang frames / full stack |
| `u` / `d` | Move to an older / newer frame |
| `ctx 6` / `path` | Nearby source / clickable location |
| `p list(locals())` / `pp locals()` | Local names / all values, potentially very large |
| `ts batch` | Tensor shape, dtype and device, with PyTorch installed |
| `n` / `s` / `r` | Next line / step in / return |
| `c` / `q` | Continue / clear breakpoints, resume and close |

Use Ctrl + G during `RUNNING` to pause at a subsequent Python line event. Ctrl + B then D detaches tmux and keeps a paused worker paused.

**Use a trusted, isolated development worker.** PDB can execute Python as the worker and inspect live requests. The listener binds to IPv4 loopback and checks the peer UID via Linux procfs. Keep the port private and use the same network namespace. A missing client times out after about 45 seconds. An attached debugger can pause indefinitely, potentially stalling other ranks.
