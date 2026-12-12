"""App Settings logic: saving settings, Windows startup / auto-shutdown tasks, update checks.

Mixed into gui.logic.AppLogic.
"""

import os
import threading
from core.update_checker import compare_versions, fetch_latest_tag, parse_version_tag
from core.version import APP_VERSION, GITHUB_RELEASES_URL

# Set while a Windows startup change waits for the app to restart elevated.
STARTUP_TASK_PENDING_KEY = "startup_task_pending"


class AppSettingsMixin:
    def sync_shutdown_task(self):
        """Sync the auto-shutdown task with Windows Task Scheduler."""
        if os.name != 'nt': return True
        
        import subprocess
        task_name = "TDitbam_AutoShutdown"
        enabled = self.app.opt_auto_shutdown.get()
        time_str = self.app.opt_shutdown_time.get().strip()
        
        # Flags to hide console window
        CREATE_NO_WINDOW = 0x08000000
        
        # 1. Always try to delete existing task first to ensure clean state
        subprocess.run(['schtasks', '/delete', '/tn', task_name, '/f'], 
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, 
                       creationflags=CREATE_NO_WINDOW)
        
        if enabled and time_str:
            # Validate time format HH:mm
            import re
            if re.match(r'^([01]?[0-9]|2[0-3]):[0-5][0-9]$', time_str):
                # 2. Create new task
                # /sc daily /st HH:mm (Run daily at specific time)
                # /tr "shutdown /s /f /t 60" (Shutdown with force and 60s delay)
                cmd = ['schtasks', '/create', '/tn', task_name, '/tr', 'shutdown /s /f /t 60', '/sc', 'daily', '/st', time_str, '/f']
                res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                     creationflags=CREATE_NO_WINDOW)
                
                if res.returncode == 0:
                    self.logger.info(f"Auto-Shutdown scheduled at {time_str} (Daily)")
                    return True
                else:
                    self.logger.error(f"Failed to schedule task. Error: {res.stderr.strip()}")
                    return False
            else:
                self.logger.error(f"Invalid shutdown time format: '{time_str}'. Use HH:mm (e.g., 23:30)")
                return False
        else:
            self.logger.info("Auto-Shutdown task disabled (or time is empty).")
            return True

    def save_app_settings(self):
        s = "settings"
        startup_changed = (
            self.app.run_on_startup.get()
            != getattr(self.app, "_saved_run_on_startup", False)
        )
        if not self.app.config.has_section(s):
            self.app.config.add_section(s)
        self.app.config.set(s, "start_minimized", str(self.app.start_minimized.get()))
        minimize_to_tray = getattr(self.app, "minimize_to_tray", None)
        if minimize_to_tray is not None:
            self.app.config.set(s, "minimize_to_tray", str(minimize_to_tray.get()))
        self.app.config.set(s, "run_on_startup", str(self.app.run_on_startup.get()))
        self.app.config.set(s, "auto_start_optimizer", str(self.app.auto_start_optimizer.get()))
        run_as_admin = getattr(self.app, "run_as_admin", None)
        if run_as_admin is not None:
            self.app.config.set(s, "run_as_admin", str(run_as_admin.get()))
        self.app.config.set(s, "windows_notifications", str(self.app.windows_notifications.get()))
        self.app.config.set(s, "auto_check_updates", str(self.app.auto_check_updates.get()))

        # The startup task runs the app with highest privileges, so creating
        # or removing it needs admin rights. Without them, remember the change
        # and finish it after the app restarts elevated.
        defer_startup_task = startup_changed and not self._app_is_admin()
        if defer_startup_task:
            self.app.config.set(s, STARTUP_TASK_PENDING_KEY, "True")

        # Save to config file
        from core.app_logger import get_config_path
        with open(get_config_path(), "w", encoding="utf-8") as f:
            self.app.config.write(f)

        self.logger.info("General application settings saved.")
        if defer_startup_task:
            self.app.ensure_admin("Windows startup")
        elif startup_changed and self.sync_startup_task():
            self.app._saved_run_on_startup = self.app.run_on_startup.get()

    def _app_is_admin(self):
        is_admin = getattr(self.app, "is_admin", None)
        return is_admin() if callable(is_admin) else True

    def finish_pending_startup_task(self):
        """Create or remove the startup task saved while running unelevated."""
        s = "settings"
        if not self.app.config.getboolean(s, STARTUP_TASK_PENDING_KEY, fallback=False):
            return
        if not self._app_is_admin():
            return
        if not self.sync_startup_task():
            return
        self.app._saved_run_on_startup = self.app.run_on_startup.get()
        self.app.config.remove_option(s, STARTUP_TASK_PENDING_KEY)
        from core.app_logger import get_config_path
        with open(get_config_path(), "w", encoding="utf-8") as f:
            self.app.config.write(f)

    def refresh_update_ui(self):
        settings_frame = self.app.frames.get("settings")
        if settings_frame is not None:
            settings_frame.refresh_update_state()

    def check_for_updates(self, automatic=False):
        """Check stable GitHub tags without blocking Tk's main thread."""
        if self._update_check_running or self.app.shutdown_event.is_set():
            return
        self._update_check_running = True
        self.app.update_status_key = "Checking GitHub tags..."
        self.refresh_update_ui()

        def worker():
            try:
                update_info = fetch_latest_tag()
                current_version = parse_version_tag(APP_VERSION)
                if current_version is None:
                    raise ValueError(f"Invalid application version: {APP_VERSION}")
                comparison = compare_versions(current_version, update_info.version)

                def apply_success():
                    self._update_check_running = False
                    self.app.latest_update_tag = update_info.tag_name
                    self.app.update_download_url = update_info.download_url
                    if comparison < 0:
                        self.app.update_status_key = "A new version is available"
                        self.logger.info(
                            f"Update available: {update_info.tag_name} "
                            f"(current: v{APP_VERSION})"
                        )
                        self.app.notify_windows(
                            "Streamer Suite",
                            f"{self.app.tr('A new version is available')}: "
                            f"{update_info.tag_name}",
                        )
                    elif comparison == 0:
                        self.app.update_status_key = "You are using the latest version"
                        self.logger.info(f"Update check complete: v{APP_VERSION} is current.")
                    else:
                        self.app.update_status_key = "This build is newer than the latest GitHub tag"
                        self.logger.info(
                            f"Development build v{APP_VERSION}; latest tag is "
                            f"{update_info.tag_name}."
                        )
                    self.refresh_update_ui()

                self.app.call_in_ui(apply_success)
            except Exception as error:
                self.logger.warning(f"Update check failed: {error}")

                def apply_error():
                    self._update_check_running = False
                    self.app.update_status_key = "Unable to check for updates"
                    self.refresh_update_ui()

                self.app.call_in_ui(apply_error)

        threading.Thread(target=worker, daemon=True).start()

    def open_update_page(self):
        """Open the matching GitHub release after an explicit user action."""
        import webbrowser

        url = self.app.update_download_url or GITHUB_RELEASES_URL
        try:
            webbrowser.open_new_tab(url)
        except Exception as error:
            self.logger.error(f"Unable to open GitHub releases: {error}")

    def sync_startup_task(self):
        """Sync the elevated startup task with Windows Task Scheduler."""
        if os.name != 'nt':
            return True
        
        import subprocess
        import sys
        task_name = "TDitbam_Startup"
        enabled = self.app.run_on_startup.get()
        
        # Flags to hide console window
        CREATE_NO_WINDOW = 0x08000000
        
        if enabled:
            # Determine path to execute
            if getattr(sys, 'frozen', False):
                app_path = sys.executable
                task_run = f'"{app_path}"'
            else:
                app_path = os.path.abspath(sys.argv[0])
                python_exe = sys.executable
                # Use pythonw if possible to avoid displaying terminal window
                if python_exe.endswith("python.exe"):
                    pythonw_exe = python_exe.replace("python.exe", "pythonw.exe")
                    if os.path.exists(pythonw_exe):
                        python_exe = pythonw_exe
                task_run = f'"{python_exe}" "{app_path}"'
                
            # Create Task
            # /sc onlogon: run at logon
            # /rl highest: run with administrator/highest privileges (bypasses UAC)
            # /f updates the task in place. Do not delete it first: if task
            # creation fails, the previously working startup entry survives.
            cmd = ['schtasks', '/create', '/tn', task_name, '/tr', task_run, '/sc', 'onlogon', '/rl', 'highest', '/f']
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                 creationflags=CREATE_NO_WINDOW)
                                 
            if res.returncode == 0:
                self.logger.info("Startup task scheduled successfully with highest privileges (bypassing UAC).")
                return True
            else:
                self.logger.error(f"Failed to schedule startup task. Error: {res.stderr.strip()}")
                return False

        delete_result = subprocess.run(
            ['schtasks', '/delete', '/tn', task_name, '/f'],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            creationflags=CREATE_NO_WINDOW,
        )
        if delete_result.returncode == 0:
            self.logger.info("Windows startup task disabled.")
            return True

        # Deleting an already absent task is also a successful disabled state.
        query_result = subprocess.run(
            ['schtasks', '/query', '/tn', task_name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=CREATE_NO_WINDOW,
        )
        if query_result.returncode != 0:
            self.logger.info("Windows startup task is already disabled.")
            return True

        error = delete_result.stderr.strip() or delete_result.stdout.strip()
        self.logger.error(f"Failed to disable the Windows startup task. Error: {error}")
        return False
