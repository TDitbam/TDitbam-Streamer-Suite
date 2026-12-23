"""Windows Tools > WinGet Manager. The Scheduler tab uses OptimizerController.

WinGet runs through ``QProcess``: output arrives as Qt events (no reader
thread, no polling) and is appended to a bounded log model in batches.
"""

import os
import shutil
import subprocess

from PySide6.QtCore import QObject, QProcess, Property, Slot

from core.windows_scripts import SCRIPTS

from ..base import StateObject
from ..models import LogModel


def find_winget():
    """Locate WinGet through PATH or its standard Windows app alias."""
    discovered = shutil.which("winget")
    if discovered:
        return discovered
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        alias_path = os.path.join(local_app_data, "Microsoft", "WindowsApps", "winget.exe")
        if os.path.isfile(alias_path):
            return alias_path
    return None


class WindowsToolsController(StateObject):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.log = LogModel(capacity=4000, trim_to=3500, parent=self)
        self.log.append_lines([app.tr("Ready to search or manage apps.")])
        self._process = None
        self._status = ("Ready", "ready")
        self._publish(False)
        self._checked = False

    def _get_log(self):
        return self.log

    logModel = Property(QObject, _get_log, constant=True)

    def _publish(self, running):
        text, style = self._status
        self.update_state(
            running=running, status=self.app.tr(text), status_style=style,
            scripts=[{"title": s.title, "author": s.author, "description": self.app.tr(s.description),
                      "command": s.command, "website": s.website} for s in SCRIPTS])

    def page_shown(self, first_visit):
        if first_visit and not self._checked:
            self._checked = True
            if not find_winget():
                self._status = ("WinGet unavailable", "error")
                self._publish(False)

    def apply_language(self):
        self._publish(self._process is not None)

    @Slot(str)
    def search(self, query):
        query = (query or "").strip()
        if query:
            self._run(["search", "--query", query, "--accept-source-agreements"])

    @Slot()
    def upgradeAll(self):
        self._run(["upgrade", "--all", "--silent", "--accept-package-agreements", "--accept-source-agreements"])

    @Slot(str)
    def install(self, package_id):
        package_id = (package_id or "").strip()
        if package_id:
            self._run(["install", "--id", package_id, "--exact", "--silent",
                       "--accept-package-agreements", "--accept-source-agreements"])

    @Slot()
    def clear(self):
        self.log.clear()

    def _run(self, arguments):
        if self._process is not None:
            return
        winget_path = find_winget()
        if not winget_path:
            self.log.clear()
            self.log.append_lines([self.app.tr("WinGet is not installed or available in PATH.")])
            self._status = ("WinGet unavailable", "error")
            self._publish(False)
            return
        self.log.clear()
        self.log.append_lines([f"> {subprocess.list2cmdline(['winget', *arguments])}", ""])
        process = QProcess(self)
        process.setProgram(winget_path)
        process.setArguments(arguments)
        process.setProcessChannelMode(QProcess.MergedChannels)
        process.readyReadStandardOutput.connect(self._read_output)
        process.finished.connect(self._finished)
        process.errorOccurred.connect(self._failed)
        self._process = process
        self._status = ("Running", "running")
        self._publish(True)
        process.start()

    @Slot()
    def _read_output(self):
        process = self._process
        if process is None:
            return
        data = bytes(process.readAllStandardOutput()).decode("utf-8", errors="replace")
        # WinGet draws spinners with carriage returns; keep only real lines.
        data = data.replace("\r\n", "\n")
        cleaned = "\n".join(part.rsplit("\r", 1)[-1] for part in data.split("\n"))
        self.log.append_text(cleaned)

    @Slot(int, QProcess.ExitStatus)
    def _finished(self, return_code, _status):
        self._read_output()
        self._release()
        if return_code == 0:
            self.log.append_lines(["", self.app.tr("Command completed successfully.")])
            self._status = ("Completed", "ready")
        else:
            self.log.append_lines(["", self.app.tr("Command failed with exit code") + f" {return_code}."])
            self._status = ("Error", "error")
        self._publish(False)

    @Slot(QProcess.ProcessError)
    def _failed(self, error):
        if error != QProcess.FailedToStart:
            return  # a crash also emits finished()
        message = self._process.errorString() if self._process else str(error)
        self._release()
        self.log.append_lines(["", self.app.tr("Error") + f": {message}"])
        self._status = ("Error", "error")
        self._publish(False)

    def _release(self):
        process, self._process = self._process, None
        if process is not None:
            process.deleteLater()

    def shutdown(self):
        process, self._process = self._process, None
        if process is not None and process.state() != QProcess.NotRunning:
            process.terminate()
            if not process.waitForFinished(1000):
                process.kill()
