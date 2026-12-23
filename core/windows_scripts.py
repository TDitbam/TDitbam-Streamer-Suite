"""Third-party Windows scripts listed on Windows Tools > Scripts.

Streamer Suite only shows and copies these commands; it never runs them. The
user pastes one into Windows PowerShell opened as administrator.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class WindowsScript:
    title: str
    author: str
    description: str
    command: str
    website: str


SCRIPTS = (
    WindowsScript(
        "WinUtil", "Chris Titus Tech",
        "Install programs, apply Windows tweaks, fix problems and manage Windows Update from one window.",
        "irm https://christitus.com/win | iex",
        "https://github.com/ChrisTitusTech/winutil",
    ),
    WindowsScript(
        "RemoveWindowsAI", "zoicware",
        "Remove or turn off Copilot, Recall and other AI features of Windows 11. Needs Windows PowerShell 5.1, not PowerShell 7.",
        '& ([scriptblock]::Create((irm "https://raw.githubusercontent.com/zoicware/RemoveWindowsAI/main/RemoveWindowsAi.ps1")))',
        "https://github.com/zoicware/RemoveWindowsAI",
    ),
)
