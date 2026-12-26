"""The worker and the tmux client share a private, one-shot marker."""

import logging
import os
import stat
import tempfile
from pathlib import Path

LOG = logging.getLogger(__name__)


def settings():
    directory = Path(os.environ.get("SGL_PDB_DIR", ""))
    if not directory.is_absolute():
        raise ValueError("Set SGL_PDB_DIR to an absolute private directory")
    port = int(os.environ.get("SGL_PDB_PORT", "4444"))
    if not 1024 <= port <= 65535:
        raise ValueError("SGL_PDB_PORT must be between 1024 and 65535")
    return directory / f"arm-{port}", port


def check_directory(directory):
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise PermissionError(f"Use a private directory owned by this user (0700): {directory}")


def arm(marker, target):
    if not target or "\n" in target or "\r" in target:
        raise ValueError("Expected a non-empty single-line request ID")
    marker.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    check_directory(marker.parent)
    # Link a complete file atomically. A second arm must never replace the first.
    with tempfile.NamedTemporaryFile(dir=marker.parent, mode="w", encoding="utf-8") as tmp:
        tmp.write(target)
        tmp.flush()
        os.link(tmp.name, marker)


def claim(marker, rid):
    try:
        check_directory(marker.parent)
        target = marker.read_text(encoding="utf-8")
        if target not in ("*", rid):
            return False
        marker.unlink()
    except FileNotFoundError:
        return False
    return True


def decode_debugger(rid, *, tp_rank=None, health_check=None):
    """Return a debugger once for a matching TP0 decode. Call set_trace in the caller."""
    if not rid or not os.environ.get("SGL_PDB_DIR"):
        return None
    try:
        marker, port = settings()
        if not marker.is_file():
            return None
        if tp_rank is None:
            from sglang.srt.runtime_context import get_parallel

            tp_rank = get_parallel().tp_rank
        if tp_rank != 0:
            return None
        if health_check is None:
            from sglang.srt.constants import is_health_check_request

            health_check = is_health_check_request(rid)
        if health_check or not claim(marker, rid):
            return None

        from .session import OutputPdb

        return OutputPdb(port)
    except Exception:
        LOG.exception("Decode debugger unavailable. Continuing the worker.")
        return None
