"""Local tmux controller. Run on the same Linux host as the instrumented worker."""

import argparse
import os
import shlex
import shutil
import socket
import subprocess
import sys
import time

from . import cheatsheet
from .gate import arm, check_directory, decode_debugger, settings
from .transport import HOST, TIMEOUT, local_socket


def run_demo():
    """A small, deterministic decode-like frame for trying the UI without a model."""
    req = {"rid": "demo", "tokens": [19, 27]}
    new_accept_len = 2
    debugger = decode_debugger(req["rid"], tp_rank=0, health_check=False)
    if debugger is not None:
        debugger.set_trace()
    total = len(req["tokens"]) + new_accept_len
    print(f"Demo complete: {total} tokens")


def wait_client(marker, port):
    print(f"Armed on TP0. Waiting for a matching decode on localhost:{port}.", flush=True)
    print(
        "Tab completes · ctx shows code · c continues · q clears and resumes · Ctrl-b d detaches",
        flush=True,
    )
    while marker.exists():
        time.sleep(0.15)
    deadline = time.monotonic() + TIMEOUT
    while time.monotonic() < deadline:
        if local_socket(port):
            os.execlp("telnet", "telnet", HOST, str(port))
        time.sleep(0.12)
    raise TimeoutError("No same-user listener. Check the worker log.")


def exists(session):
    return (
        subprocess.run(
            ["tmux", "has-session", "-t", "=" + session], stderr=subprocess.DEVNULL
        ).returncode
        == 0
    )


def start(marker, port, session, rid):
    if exists(session):
        raise RuntimeError(f"Session already exists. Use tmux attach -t {session}")
    if not sys.platform.startswith("linux") or not os.access("/proc/net/tcp", os.R_OK):
        raise RuntimeError("Run arm on Linux with readable /proc/net/tcp")
    if not shutil.which("telnet"):
        raise RuntimeError("Install a telnet client first")
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind((HOST, port))
    # Pass the exact interpreter, directory and port even if tmux has an old environment.
    command = shlex.join(
        [
            "exec",
            "env",
            f"SGL_PDB_DIR={marker.parent}",
            f"SGL_PDB_PORT={port}",
            sys.executable,
            "-m",
            "sgl_remote_pdb",
            "_wait",
        ]
    )
    arm(marker, rid)
    try:
        pane = subprocess.check_output(
            [
                "tmux",
                "new-session",
                "-dP",
                "-F",
                "#{pane_id}",
                "-s",
                session,
                "-x",
                "165",
                "-y",
                "38",
                "-c",
                os.getcwd(),
                command,
            ],
            text=True,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        marker.unlink(missing_ok=True)
        raise
    try:
        subprocess.run(
            ["tmux", "set-option", "-pt", pane, "@sgl_pdb_marker", str(marker)], check=True
        )
        cheatsheet.install(pane)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"Status line unavailable: {exc}", file=sys.stderr)
    print(f"tmux attach -t {session}")


def main():
    parser = argparse.ArgumentParser(prog="sgl-pdb", description=__doc__)
    parser.add_argument(
        "action",
        choices=("arm", "attach", "disarm", "status", "demo", "_wait"),
        metavar="{arm,attach,disarm,status,demo}",
        help="arm a stop, attach tmux, cancel a pending stop, inspect state, or run a CPU demo",
    )
    parser.add_argument("rid", nargs="?", help="optional exact request ID for arm")
    args = parser.parse_args()
    if args.rid is not None and args.action != "arm":
        parser.error("Only arm accepts a request ID")
    try:
        marker, port = settings()
        session = f"sgl-pdb-{port}"
        if args.action == "demo":
            if not marker.exists():
                raise RuntimeError("Run sgl-pdb arm first (demo request ID: demo)")
            run_demo()
        elif args.action == "_wait":
            wait_client(marker, port)
        elif args.action == "arm":
            start(marker, port, session, args.rid if args.rid is not None else "*")
        elif args.action == "attach":
            os.execlp("tmux", "tmux", "attach-session", "-t", "=" + session)
        elif args.action == "disarm":
            check_directory(marker.parent)
            try:
                marker.unlink()
            except FileNotFoundError:
                raise RuntimeError("No pending marker. Use q in an active debugger.") from None
            if exists(session):
                # Only remove this tool's waiting pane. Preserve other user panes.
                panes = subprocess.check_output(
                    [
                        "tmux",
                        "list-panes",
                        "-s",
                        "-t",
                        "=" + session,
                        "-F",
                        "#{pane_id} #{@sgl_pdb_marker}",
                    ],
                    text=True,
                )
                for row in panes.splitlines():
                    pane, _, path = row.partition(" ")
                    if path == str(marker):
                        subprocess.run(["tmux", "kill-pane", "-t", pane], check=True)
            print("Pending breakpoint cancelled.")
        else:
            print(f"{session}: pending={marker.is_file()} tmux={exists(session)}")
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"sgl-pdb: {exc}\n")
    return 0
