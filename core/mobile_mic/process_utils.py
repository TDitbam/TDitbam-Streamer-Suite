"""Small subprocess helpers that never open a console window."""

import os
import subprocess
from dataclasses import dataclass

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


@dataclass
class CommandResult:
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self):
        return self.returncode == 0

    @property
    def output(self):
        return "\n".join(part for part in (self.stdout.strip(), self.stderr.strip()) if part)


def run_hidden(args, timeout=15.0, env=None, input_text=None):
    """Run a short command without a shell and without a console window."""
    try:
        completed = subprocess.run(
            [str(arg) for arg in args],
            input=input_text,
            stdin=None if input_text is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env,
            shell=False,
            creationflags=CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired as error:
        stdout = error.stdout or ""
        if isinstance(stdout, bytes):
            stdout = stdout.decode("utf-8", "replace")
        return CommandResult(-1, stdout, f"Timed out after {timeout:.0f} s")
    except OSError as error:
        return CommandResult(-2, "", str(error))
    return CommandResult(completed.returncode, completed.stdout or "", completed.stderr or "")
