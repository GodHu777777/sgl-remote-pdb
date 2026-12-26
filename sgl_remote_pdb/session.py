"""Remote PDB for TP0. Handle pause keys in the trace loop, not via signals."""

from contextlib import suppress
import socket
import time

from .completion import InteractivePdb


class OutputPdb(InteractivePdb):
    _running = False
    _closed = False
    _poll_at = 0.0

    def _close(self):
        if self._closed:
            return
        self._closed = True
        self._running = False
        with suppress(OSError, ValueError):
            self.handle.close()
        with suppress(OSError):
            self.handle.connection.close()

    def do_continue(self, arg):
        if not self.breaks:
            self.set_continue()
            self._close()
            return 1
        self.message("RUNNING   Waiting for a breakpoint. Press Ctrl+G to return to PDB.")
        self._running = True
        self.set_continue()
        return 1

    do_c = do_cont = do_continue

    def do_quit(self, arg):
        """Drop breakpoints, resume the worker and close the debug session."""
        self.clear_all_breaks()
        self.set_continue()
        self._close()
        return 1

    do_q = do_exit = do_EOF = do_quit

    def interaction(self, frame, traceback):
        self._running = False
        try:
            super().interaction(frame, traceback)
        except (OSError, EOFError):
            self.do_quit("")

    def dispatch_line(self, frame):
        if self._running and time.monotonic() >= self._poll_at:
            self._poll_at = time.monotonic() + 0.1
            try:
                data = self.handle.connection.recv(4096, socket.MSG_DONTWAIT)
            except BlockingIOError:
                data = None
            except OSError:
                data = b""
            if data == b"":
                self.do_quit("")
                return None
            if data and (b"\x07" in data or b"\x03" in data or b"\xff\xf4" in data):
                self._running = False
                self.set_step()
        return super().dispatch_line(frame)
