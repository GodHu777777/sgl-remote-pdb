"""Compact, session-local PDB hints in the right end of tmux's existing status row."""

import subprocess


def hints(*items):
    return (
        "  ".join(f"#[fg=colour80 bold]{key}#[nobold fg=colour252] {label}" for key, label in items)
        + " "
    )


def install(main):
    session = subprocess.check_output(
        ["tmux", "display-message", "-pt", main, "#{session_id}"], text=True
    ).strip()
    if not session:
        raise RuntimeError("PDB session has closed")

    stack = (("ws", "栈"), ("u/d", "切帧"))
    names = ("p list(locals())", "变量名")
    values = ("pp locals()", "全部值")
    # tmux 3.2 compares strings. Left-pad the width for numeric ordering.
    right = (
        "#{?#{>=:#{p-3:client_width},100},#{@pdb_full},"
        "#{?#{>=:#{p-3:client_width}, 80},#{@pdb_mid},"
        "#{?#{>=:#{p-3:client_width}, 57},#{@pdb_small},ws  u/d }}}"
    )
    options = {
        "@pdb_full": hints(*stack, names, values, ("ts x", "张量")),
        "@pdb_mid": hints(*stack, ("p [*locals()]", "变量名"), ("pp locals()", "值")),
        "@pdb_small": hints(*stack, ("pp locals()", "值")),
        "status-position": "top",
        "status-style": "bg=colour235,fg=colour246",
        "status-left-length": "18",
        "status-left": "#[fg=colour222 bold] #{session_name}  #[default]",
        "status-right-length": "90",
        "status-right": right,
    }
    command = ["tmux"]
    for key, value in options.items():
        command.extend(["set-option", "-t", session, key, value, ";"])
    subprocess.run(command[:-1], check=True)
