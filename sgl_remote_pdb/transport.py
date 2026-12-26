"""Loopback transport adapted from remote-pdb 2.1.0. See LICENSE.remote-pdb."""

import os
import re
import socket
import sys
import time
from contextlib import suppress
from pdb import Pdb

HOST = "127.0.0.1"
TIMEOUT = 45


def local_socket(port, peer_port=0):
    """Verify an IPv4 loopback listener or established peer in this Linux netns."""
    local = f"0100007F:{port:04X}"
    peer = f"0100007F:{peer_port:04X}" if peer_port else "00000000:0000"
    state = "01" if peer_port else "0A"
    uid = str(os.geteuid())
    with open("/proc/net/tcp", encoding="ascii") as table:
        for line in table:
            fields = line.split()
            if fields[1:4] == [local, peer, state] and fields[7] == uid:
                return True
    return False


def accept_client(port, timeout=TIMEOUT):
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind((HOST, port))
        listener.listen(1)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            listener.settimeout(max(0.01, deadline - time.monotonic()))
            connection, address = listener.accept()
            try:
                if address[0] == HOST and local_socket(address[1], port):
                    connection.settimeout(None)
                    return connection
            except BaseException:
                connection.close()
                raise
            connection.close()
    raise TimeoutError("No same-user loopback client connected")


class TerminalWriter:
    def __init__(self, connection):
        self.connection = connection
        self.closed = False

    def write(self, text):
        if not self.closed:
            try:
                self.connection.sendall(re.sub(r"\r?\n", "\r\n", text).encode("utf-8", "replace"))
            except OSError:
                with suppress(OSError):
                    self.connection.shutdown(socket.SHUT_RDWR)
        return len(text)

    def flush(self):
        pass

    def close(self):
        self.closed = True


class RemotePdb(Pdb):
    def __init__(self, port):
        self.handle = TerminalWriter(accept_client(port))
        # The completion layer installs its own reader before the first prompt.
        super().__init__(stdin=self.handle, stdout=self.handle, nosigint=True, readrc=False)
        self.use_rawinput = False

    def set_trace(self, frame=None):
        # Stop at the next line in the instrumented frame, not inside this module.
        super().set_trace(frame if frame is not None else sys._getframe().f_back)
