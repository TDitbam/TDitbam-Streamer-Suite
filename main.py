import logging
import os
import sys


def _app_data_dir():
    """Same folder as core.app_logger.get_app_dir(), without importing it.

    Importing app_logger opens log files, which must wait until this process
    owns the single-instance lock.
    """
    if os.name == "nt":
        return os.path.join(os.environ.get("APPDATA", ""), "TDitbam-Streamer-Suite")
    return os.path.join(os.path.expanduser("~"), ".tditbam-streamer-suite")


def use_legacy_ui():
    """The CustomTkinter UI stays available as a temporary rollback."""
    return "--legacy-ui" in sys.argv[1:] or os.environ.get("STREAMER_SUITE_UI", "").lower() == "legacy"


def run_legacy_ui(engine, instance):
    import customtkinter as ctk
    from gui.app import App

    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("blue")
    App(engine, instance_guard=instance).run()


def run_ui(engine, instance):
    if use_legacy_ui():
        run_legacy_ui(engine, instance)
        return
    try:
        import PySide6  # noqa: F401
    except ImportError as error:
        # PySide6 missing from a source checkout: keep the app usable.
        logging.getLogger("StreamerSuite").warning(f"Qt UI unavailable ({error}); using the legacy UI")
        run_legacy_ui(engine, instance)
        return
    from gui.qt.app import run as run_qml_ui

    run_qml_ui(engine, instance_guard=instance)


def show_startup_error(text):
    if os.name == "nt":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, text, "Startup Error", 0x10)
            return
        except (AttributeError, OSError):
            pass
    print(text, file=sys.stderr)


def main():
    # Ensure working directory is the script's directory
    script_dir = os.path.dirname(os.path.abspath(__file__))
    os.chdir(script_dir)

    # Add script directory to sys.path for robust module imports
    if script_dir not in sys.path:
        sys.path.insert(0, script_dir)

    # `StreamerSuite.exe --shortcut "Name"` / `--list-shortcuts` from cmd:
    # run it and exit, without the window, the single-instance lock or UAC.
    from core import shortcuts
    shortcut_exit = shortcuts.cli(sys.argv[1:], sys.executable)
    if shortcut_exit is not None:
        sys.exit(shortcut_exit)

    from core import elevation
    from core.own_cores import limit_own_cores

    # Before any thread starts; also for the scheduled cleanups below.
    own_cores = limit_own_cores()

    # Automatic junk cleanup, started by Windows Task Scheduler
    # (core/cleanup_schedule.py): no window, also beside a running copy.
    if "--cleanup" in sys.argv[1:]:
        from optimizer.optimizer_core import cleanup_run

        sys.exit(cleanup_run.main("--skip-game" in sys.argv[1:], elevation.is_admin()))

    # Hourly RAM cleanup, also from Task Scheduler.
    if "--free-ram" in sys.argv[1:]:
        from optimizer.optimizer_core import ram_cleanup

        sys.exit(ram_cleanup.main())

    from core.single_instance import SingleInstance

    # Acquire the process lock before importing GUI/TTS modules. This prevents
    # a duplicate launch from initializing audio, collectors, tray icons, or
    # log handlers before it is rejected.
    # A separate instance name lets tests run beside an installed copy.
    instance = SingleInstance(os.environ.get("STREAMER_SUITE_INSTANCE") or "TDitbamStreamerSuite")
    if elevation.is_elevated_relaunch():
        # The normal-user copy that started this one is still exiting.
        acquired = elevation.acquire_after_relaunch(instance)
    else:
        acquired = instance.acquire()
    if not acquired:
        if os.name != "nt":
            print("TDitbam Streamer Suite is already running.")
        return

    # The app runs as a normal user. Restart elevated right away only when a
    # setting needs admin rights from launch. If the user declines the UAC
    # prompt, keep running as a normal user instead of closing.
    # STREAMER_SUITE_NO_ELEVATE=1 is for development/benchmark runs only.
    if (
        os.name == "nt"
        and os.environ.get("STREAMER_SUITE_NO_ELEVATE") != "1"
        and not elevation.is_admin()
        and not elevation.is_elevated_relaunch()
        and elevation.startup_needs_admin(
            os.path.join(_app_data_dir(), "config.ini"),
            os.path.join(_app_data_dir(), "cpu-stability.json"),
        )
    ):
        instance.release()
        if elevation.relaunch_as_admin():
            return
        if not instance.acquire():
            return

    try:
        from core.app_logger import get_logger
        from core.tts_engine import ChatTTSEngine

        if own_cores:
            get_logger("App").info(f"Streamer Suite runs on the {own_cores}")
        engine = ChatTTSEngine()
        run_ui(engine, instance)
    except Exception as e:
        show_startup_error(f"Failed to start application:\n{e}")
        raise
    finally:
        try:
            # Save pending logs while this process still owns the app lock.
            logging.shutdown()
        finally:
            instance.release()


if __name__ == "__main__":
    main()
