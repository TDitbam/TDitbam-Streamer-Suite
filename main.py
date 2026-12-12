import sys
import logging
import os
import ctypes

def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin()
    except:
        return False

def use_legacy_ui():
    """The CustomTkinter UI stays available as a temporary rollback."""
    return "--legacy-ui" in sys.argv[1:] or os.environ.get("STREAMER_SUITE_UI", "").lower() == "legacy"


def run_legacy_ui(engine, instance):
    import customtkinter as ctk
    from gui.app import App

    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("blue")
    App(engine, instance_guard=instance).run()


def show_startup_error(text):
    if os.name == "nt":
        try:
            ctypes.windll.user32.MessageBoxW(None, text, "Startup Error", 0x10)
            return
        except Exception:
            pass
    print(text, file=sys.stderr)


def main():
    # Ensure working directory is the script's directory
    script_dir = os.path.dirname(os.path.abspath(__file__))
    os.chdir(script_dir)
    
    # Add script directory to sys.path for robust module imports
    if script_dir not in sys.path:
        sys.path.insert(0, script_dir)

    # Administrator Elevation Logic for Windows
    # STREAMER_SUITE_NO_ELEVATE=1 is for development/benchmark runs only.
    if os.name == 'nt' and os.environ.get("STREAMER_SUITE_NO_ELEVATE") != "1":
        if not is_admin():
            print("[*] Requesting Administrator privileges...")
            executable = sys.executable
            params = f'"{os.path.abspath(sys.argv[0])}" ' + ' '.join(sys.argv[1:])
            try:
                ctypes.windll.shell32.ShellExecuteW(None, "runas", executable, params, None, 1)
            except Exception as e:
                print(f"[!] Failed to elevate: {e}")
            sys.exit(0)

    # Acquire the process lock before importing GUI/TTS modules. This prevents
    # a duplicate launch from initializing audio, collectors, tray icons, or
    # log handlers before it is rejected.
    from core.single_instance import SingleInstance

    # A separate instance name lets tests run beside an installed copy.
    instance = SingleInstance(os.environ.get("STREAMER_SUITE_INSTANCE") or "TDitbamStreamerSuite")
    if not instance.acquire():
        if os.name != "nt":
            print("TDitbam Streamer Suite is already running.")
        return

    try:
        from core.tts_engine import ChatTTSEngine

        engine = ChatTTSEngine()
        if use_legacy_ui():
            run_legacy_ui(engine, instance)
        else:
            try:
                import PySide6  # noqa: F401
            except ImportError as error:
                # PySide6 missing from a source checkout: keep the app usable.
                logging.getLogger("StreamerSuite").warning(f"Qt UI unavailable ({error}); using the legacy UI")
                run_legacy_ui(engine, instance)
            else:
                from gui.qt.app import run as run_qml_ui

                run_qml_ui(engine, instance_guard=instance)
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
