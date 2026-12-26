"""SGLang frame views and links for VS Code Remote SSH."""

import linecache
import os

from .transport import RemotePdb as BasePdb


def mapped(name, reverse=False):
    """Map absolute source paths in both directions at directory boundaries."""
    for spec in os.environ.get("SGL_PDB_PATH_MAP", "").split(";"):
        runtime, sep, editor = spec.partition("=")
        if not sep or not os.path.isabs(runtime) or not os.path.isabs(editor):
            continue
        source, target = runtime.rstrip("/"), editor.rstrip("/")
        if reverse:
            source, target = target, source
        if name == source or name.startswith(source + "/"):
            return target + name[len(source) :]
    return name


def is_sglang(frame):
    name = frame.f_globals.get("__name__", "")
    return name == "sglang" or name.startswith("sglang.") or "/sglang/" in frame.f_code.co_filename


def color(text, code):
    return f"\033[{code}m{text}\033[0m"


def syntax(lines):
    plain = [s.rstrip("\n") for s in lines]
    text = "\n".join(plain)
    try:
        from pygments import highlight
        from pygments.formatters.terminal256 import Terminal256Formatter
        from pygments.lexers.python import PythonLexer

        formatted = highlight(
            text, PythonLexer(stripnl=False, ensurenl=False), Terminal256Formatter(style="one-dark")
        )
        result = formatted.split("\n")
        return result if len(result) == len(plain) else plain
    except Exception:
        return plain


class SourcePdb(BasePdb):
    """RemotePdb with compact stack frames and source links for VS Code Remote SSH."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._enable(True)

    def _enable(self, enabled):
        self._modern = enabled
        self.prompt = (
            color("TP0", "1;38;5;80") + color(" (Pdb) ", "1;38;5;117") if enabled else "(Pdb) "
        )

    def lookupmodule(self, filename):
        return super().lookupmodule(mapped(filename, reverse=True))

    def _location(self, entry):
        frame, number = entry
        return f"{mapped(frame.f_code.co_filename)}:{number or frame.f_lineno}"

    def _source(self, lines, first, breaks, frame):
        here = frame.f_lineno if frame else None
        exc = self.tb_lineno.get(frame) if frame else None
        result = []
        for i, text in enumerate(syntax(lines), first):
            arrow = "▶" if i == here else "!" if i == exc else " "
            flag = "●" if i in breaks else " "
            gutter = color(
                f"{arrow}{flag}{i:5} │ ",
                "1;38;5;222" if i == here else "38;5;204" if flag == "●" else "38;5;103",
            )
            result.append(gutter + text.expandtabs(4))
        if result:
            self.message("\n".join(result))

    def _print_lines(self, lines, start, breaks=(), frame=None):
        if not self._modern:
            return super()._print_lines(lines, start, breaks, frame)
        if frame is not None:
            self.message("  " + color(self._location((frame, start)), "38;5;117"))
        self._source(lines, start, breaks, frame)

    def _label(self, entry):
        frame, n = entry
        active = frame is self.curframe
        mark = color("▶ ", "1;38;5;222") if active else "  "
        loc = color(self._location(entry), "1;38;5;117" if active else "38;5;110")
        return mark + loc + "  " + color(frame.f_code.co_name + "()", "38;5;80")

    def print_stack_trace(self, sgl_only=False):
        if not self._modern and not sgl_only:
            return super().print_stack_trace()
        lines = [self._label(pair) for pair in self.stack if not sgl_only or is_sglang(pair[0])]
        self.message("\n".join(lines) or "No SGLang frames.")

    def print_stack_entry(self, frame_lineno, prompt_prefix="\n-> "):
        if not self._modern:
            return super().print_stack_entry(frame_lineno, prompt_prefix)
        try:
            self._context(frame_lineno, 3)
        except Exception:
            super().print_stack_entry(frame_lineno, prompt_prefix)

    def _context(self, entry, radius):
        frame, num = entry
        name = frame.f_code.co_filename
        num = num or frame.f_lineno
        self.message(self._label(entry))
        lines = linecache.getlines(name, frame.f_globals)
        first = max(1, num - radius)
        self._source(lines[first - 1 : num + radius], first, self.get_file_breaks(name), frame)

    def do_ctx(self, arg):
        """ctx [0..30]  Show nearby source and a clickable host location."""
        if arg and (not arg.isdecimal() or len(arg) > 2 or int(arg) > 30):
            return self.error("Usage: ctx [0..30]")
        self._context(self.stack[self.curindex], int(arg or 3))

    def do_ws(self, arg):
        """ws  Show just the SGLang call frames. Use w for the full stack."""
        self.print_stack_trace(sgl_only=True)

    def do_path(self, arg):
        """path  Print the VS Code Remote SSH path."""
        entry = self.stack[self.curindex]
        self.message(self._location(entry))

    def do_ts(self, arg):
        """ts [name]  List tensor metadata without copying data from the GPU."""
        try:
            import torch
        except ImportError:
            return self.error("ts requires PyTorch in the worker environment")
        name = arg.strip()
        scope = self.curframe_locals
        if not name and "forward_batch" in scope:
            name = "forward_batch"
        if name and name not in scope:
            return self.error("Use a local name, for example ts forward_batch")
        obj = scope.get(name)
        if not name or isinstance(obj, dict):
            items = scope if not name else obj
        elif isinstance(obj, torch.Tensor):
            items = {name: obj}
        else:
            items = getattr(obj, "__dict__", {})
        rows = []
        for key, value in items.items():
            if isinstance(value, torch.Tensor):
                shape = str(tuple(value.shape))
                rows.append(
                    f"  {str(key):<33} {shape:<21} {str(value.dtype)[6:]:<12} {value.device}"
                )
        if rows:
            self.message(color(f"  {'Tensor':<33} {'Shape':<21} {'Dtype':<12} Device", "1;38;5;80"))
            self.message("\n".join(rows))
        else:
            self.message("No tensors directly on this object.")

    def do_ui(self, arg):
        """ui [on|off]  Switch between the source view and classic PDB."""
        if arg not in ("on", "off", ""):
            return self.error("Usage: ui [on|off]")
        self._enable(arg != "off")
        self.print_stack_entry(self.stack[self.curindex])
