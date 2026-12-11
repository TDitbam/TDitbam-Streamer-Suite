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


def main():
    # Ensure working directory is the script's directory
    script_dir = os.path.dirname(os.path.abspath(__file__))
    os.chdir(script_dir)

    # Add script directory to sys.path for robust module imports
    if script_dir not in sys.path:
        sys.path.insert(0, script_dir)

    from core import elevation
    from core.single_instance import SingleInstance

    # Acquire the process lock before importing GUI/TTS modules. This prevents
    # a duplicate launch from initializing audio, collectors, tray icons, or
    # log handlers before it is rejected.
    instance = SingleInstance()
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
    if (
        os.name == "nt"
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
        import customtkinter as ctk
        from core.tts_engine import ChatTTSEngine
        from gui.app import App

        # Set theme
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        # Initialize Core Engine
        engine = ChatTTSEngine()

        # Initialize Main App
        app = App(engine, instance_guard=instance)

        # Start the application
        app.run()
    except Exception as e:
        import tkinter.messagebox as messagebox
        messagebox.showerror("Startup Error", f"Failed to start application:\n{e}")
        raise
    finally:
        try:
            # Save pending logs while this process still owns the app lock.
            logging.shutdown()
        finally:
            instance.release()


if __name__ == "__main__":
    main()
