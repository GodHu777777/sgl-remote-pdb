"""Exercise the real debugger without SGLang, model files or GPUs."""

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path


@unittest.skipUnless(
    sys.platform == "linux" and shutil.which("tmux") and shutil.which("telnet"),
    "requires Linux, tmux, and telnet",
)
class TerminalTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.env = os.environ.copy()
        self.env.pop("TMUX", None)
        self.env.pop("TMUX_PANE", None)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        self.session = f"sgl-pdb-{port}"
        self.env.update(
            TMUX_TMPDIR=temp.name,
            SGL_PDB_DIR=temp.name,
            SGL_PDB_PORT=str(port),
            TERM="xterm-256color",
        )
        self.cmd = [sys.executable, "-m", "sgl_remote_pdb"]
        self.marker = Path(temp.name) / f"arm-{port}"
        # Always address the test socket explicitly when driving a pane.
        self.tmux = ["tmux", "-S", f"{temp.name}/tmux-{os.getuid()}/default"]
        self.addCleanup(self.cleanup_session)

    def cleanup_session(self):
        subprocess.run(self.tmux + ["kill-server"], env=self.env, stderr=subprocess.DEVNULL)

    def invoke(self, *args):
        return subprocess.check_output(
            args, env=self.env, text=True, stderr=subprocess.STDOUT, timeout=10
        ).strip()

    def wait_text(self, text):
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            pane = self.invoke(*self.tmux, "capture-pane", "-pt", self.session)
            if text in pane:
                return
            time.sleep(0.1)
        self.fail(f"Missing {text!r} in {pane!r}")

    def send(self, *keys):
        self.invoke(*self.tmux, "send-keys", "-t", self.session, *keys)

    def test_disarm(self):
        self.invoke(*self.cmd, "arm", "pending")
        self.assertEqual(self.marker.read_text(), "pending")
        self.invoke(*self.cmd, "disarm")
        self.assertFalse(self.marker.exists())
        self.assertIn("tmux=False", self.invoke(*self.cmd, "status"))

    def test_decode(self):
        self.invoke(*self.cmd, "arm", "demo")
        self.wait_text("Armed on TP0")
        self.assertEqual(
            self.invoke(
                *self.tmux,
                "display-message",
                "-pt",
                self.session,
                "#{status-position} #{window_panes}",
            ),
            "top 1",
        )
        child = subprocess.Popen(
            self.cmd + ["demo"],
            env=self.env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        try:
            self.wait_text("TP0 (Pdb)")
            self.wait_text("total = len")
            self.assertFalse(self.marker.exists())
            self.send("p new_acc", "Tab")
            self.wait_text("p new_accept_len")
            self.send("Enter")
            self.wait_text("\n2\n")
            self.send("ws", "Enter")
            self.wait_text("No SGLang frames.")
            self.send("q", "Enter")
            output, _ = child.communicate(timeout=10)
            self.assertEqual(child.returncode, 0, output)
            self.assertIn("Demo complete: 4 tokens", output)
        finally:
            if child.poll() is None:
                child.kill()
                child.communicate()


if __name__ == "__main__":
    unittest.main()
