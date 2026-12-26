"""RemotePdb line editing and completion for the existing telnet client."""

import asyncio
import builtins
import inspect
import re
from concurrent.futures import ThreadPoolExecutor

from prompt_toolkit import PromptSession
from prompt_toolkit.application import create_app_session
from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.contrib.telnet.server import TelnetConnection
from prompt_toolkit.formatted_text import ANSI
from prompt_toolkit.history import InMemoryHistory
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.key_binding.bindings.completion import generate_completions
from prompt_toolkit.output.vt100 import Vt100_Output
from prompt_toolkit.styles import Style
from .ui import SourcePdb

# Do not eval arbitrary expressions or call getters while listing candidates.
TOKEN = re.compile(r"([A-Za-z_]\w*(?:(?:\[\d+\])|\.\w*)*)$")
PART = re.compile(r"([a-zA-Z_]\w*)|\[(\d+)\]")
THEME = Style.from_dict(
    {
        "completion-menu.completion": "bg:#212838 #d7e2f7",
        "completion-menu.completion.current": "bg:#80d4cd #142032 bold",
        "completion-menu.meta.completion": "bg:#283448 #99aec7",
        "completion-menu.meta.completion.current": "bg:#80d4cd #142032",
    }
)


def fields(obj):
    try:
        data = object.__getattribute__(obj, "__dict__")
    except (TypeError, AttributeError):
        return {}
    out = dict(data) if type(data) is dict else {}
    for group in ("_modules", "_parameters", "_buffers"):
        if type(out.get(group)) is dict:
            out.update(out[group])
    return out


def resolve(path, scope):
    obj = None
    for i, (key, index) in enumerate(PART.findall(path)):
        if i == 0:
            obj = scope[key]
        elif index:
            if type(obj) not in (tuple, list):
                raise KeyError(index)
            obj = obj[int(index)]
        else:
            items = fields(obj)
            obj = items[key] if key in items else inspect.getattr_static(obj, key)
    return obj


class PdbCompleter(Completer):
    def __init__(self, debugger):
        self.pdb = debugger

    def get_completions(self, document, complete_event):
        p = self.pdb
        before = document.text_before_cursor.lstrip()
        token = TOKEN.search(before)
        text = token[1] if token else ""
        if not text and before and not before[-1].isspace():
            return
        scope = {**vars(builtins), **p.curframe.f_globals, **p.curframe_locals}
        items = {}
        owner, dot, prefix = text.rpartition(".")
        try:
            if dot:
                obj = resolve(owner, scope)
                for cls in type(obj).__mro__:
                    items.update(dict.fromkeys(vars(cls), "method / attr"))
                if isinstance(obj, type):
                    items.update(dict.fromkeys(vars(obj), "class"))
                items.update(dict.fromkeys(fields(obj), "field"))
            else:
                if text:
                    items.update(dict.fromkeys(vars(builtins), "builtin"))
                    items.update(dict.fromkeys(p.curframe.f_globals, "global"))
                items.update(dict.fromkeys(p.curframe_locals, "local"))
                if before == text or before.startswith("help "):
                    items.update(dict.fromkeys(p.completenames(""), "pdb"))
                    items.update(dict.fromkeys(p.aliases, "alias"))
        except (KeyError, AttributeError, TypeError, IndexError, ValueError):
            return
        keys = [
            k
            for k in items
            if isinstance(k, str)
            and k.startswith(prefix)
            and (prefix.startswith("_") or not k.startswith("_"))
        ]
        for k in sorted(keys, key=lambda key: (items[key] not in ("local", "field", "pdb"), key)):
            yield Completion(k, start_position=-len(prefix), display_meta=items[k])


class TelnetInput:
    def __init__(self, debugger):
        self.debugger = debugger
        self.socket = debugger.handle.connection
        self.peer = None
        self.history = InMemoryHistory()
        self.bindings = KeyBindings()
        self.bindings.add("tab")(generate_completions)

        @self.bindings.add("s-tab")
        def previous(event):
            buf = event.current_buffer
            if buf.complete_state:
                buf.complete_previous()
            else:
                buf.start_completion(select_last=True)

    async def _read(self):
        loop = asyncio.get_running_loop()
        sock = self.socket
        with create_pipe_input() as pipe:
            if self.peer is None:
                self.peer = TelnetConnection(
                    sock, sock.getpeername(), None, None, "utf-8", THEME, pipe, enable_cpr=False
                )
            peer = self.peer
            peer.vt100_input = pipe

            def receive():
                try:
                    data = sock.recv(4096)
                except (ConnectionError, OSError):
                    data = b""
                if not data:
                    loop.remove_reader(sock)
                    pipe.close()
                    return
                peer.feed(data)

            loop.add_reader(sock, receive)
            try:
                if peer.vt100_output is None:
                    try:
                        await asyncio.wait_for(peer._ready.wait(), 1.2)
                    except asyncio.TimeoutError:
                        peer.vt100_output = Vt100_Output(
                            peer.stdout, lambda: peer.size, term="xterm-256color", enable_cpr=False
                        )
                with create_app_session(input=pipe, output=peer.vt100_output):
                    ui = PromptSession(
                        history=self.history,
                        completer=PdbCompleter(self.debugger),
                        key_bindings=self.bindings,
                        style=THEME,
                        complete_while_typing=False,
                        reserve_space_for_menu=5,
                        enable_history_search=True,
                    )
                    while True:
                        try:
                            text = await ui.prompt_async(
                                ANSI(self.debugger._display_prompt), handle_sigint=False
                            )
                            return text + "\n"
                        except KeyboardInterrupt:
                            continue
                        except EOFError:
                            return ""
            finally:
                loop.remove_reader(sock)

    def readline(self, *args):
        # Keep asyncio and terminal state separate from the scheduler's loop.
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="pdb-input") as pool:
            return pool.submit(asyncio.run, self._read()).result()


class InteractivePdb(SourcePdb):
    @property
    def prompt(self):
        return "" if isinstance(getattr(self, "stdin", None), TelnetInput) else self._display_prompt

    @prompt.setter
    def prompt(self, value):
        self._display_prompt = value

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.stdin = TelnetInput(self)
