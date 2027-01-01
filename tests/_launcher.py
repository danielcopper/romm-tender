"""Runs the real ``bin/tender-rom-launcher`` apart from this machine: its own runtime directory, its own PATH.

The PATH holds the coreutils the launcher calls and nothing else, so no test
opens a real window; a window program is there only as a stand-in a test asks
for, which writes down what it was called with. The two waits the script spells
as constants are shortened in a copy of it.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "bin" / "tender-rom-launcher"

_COREUTILS = ("mkdir", "mkfifo", "mv", "rm", "stat", "timeout")

# Writes its arguments, each ended by a NUL, and the loader variables it was started with.
_WINDOW = """#!/bin/bash
printf '%s\\0' "$@" >"{shown}"
printf '%s|%s' "${{LD_LIBRARY_PATH-unset}}" "${{LD_PRELOAD-unset}}" >"{shown}.loader"
{then}
"""


class Launcher:
    def __init__(self, tmp_path: Path, *, runtime: Path | None, answer_wait: int = 15, window_stays: int = 15) -> None:
        self._dir = tmp_path / "launcher-under-test"
        self._bin = self._dir / "bin"
        self._bin.mkdir(parents=True)
        for tool in _COREUTILS:
            found = shutil.which(tool)
            assert found is not None
            (self._bin / tool).symlink_to(found)
        text = SCRIPT.read_text(encoding="utf-8")
        for name, seconds in (("ANSWER_WAIT", answer_wait), ("WINDOW_STAYS", window_stays)):
            line = f"readonly {name}=15\n"
            assert text.count(line) == 1
            text = text.replace(line, f"readonly {name}={seconds}\n")
        self._script = self._dir / "tender-rom-launcher"
        self._script.write_text(text, encoding="utf-8")
        self.env = {"PATH": str(self._bin)}
        if runtime is not None:
            self.env["XDG_RUNTIME_DIR"] = str(runtime)

    def add_window_program(self, name: str, *, then: str = "exit 1") -> None:
        path = self._bin / name
        path.write_text(_WINDOW.format(shown=self._dir / name, then=then), encoding="utf-8")
        path.chmod(0o755)

    def replace_tool(self, name: str, script: str) -> None:
        path = self._bin / name
        path.unlink(missing_ok=True)
        path.write_text(f"#!/bin/bash\n{script}\n", encoding="utf-8")
        path.chmod(0o755)

    def record_of(self, name: str) -> Path:
        """The file the window program *name* writes what it was called with into: beside bin/, under its own name."""
        return self._dir / name

    def shown(self, name: str) -> list[str] | None:
        """What the window program *name* was called with, or ``None`` where it was not."""
        path = self.record_of(name)
        return path.read_text(encoding="utf-8").split("\0")[:-1] if path.exists() else None

    def loader_of(self, name: str) -> str:
        return (self._dir / f"{name}.loader").read_text(encoding="utf-8")

    def start(self, *args: str) -> subprocess.Popen[str]:
        bash = shutil.which("bash")
        assert bash is not None
        return subprocess.Popen(
            [bash, str(self._script), *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=self.env,
        )

    def run(self, *args: str) -> subprocess.CompletedProcess[str]:
        process = self.start(*args)
        out, err = process.communicate(timeout=30)
        return subprocess.CompletedProcess(process.args, process.returncode, out, err)
