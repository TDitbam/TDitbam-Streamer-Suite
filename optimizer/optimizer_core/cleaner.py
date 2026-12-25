import os
import platform

def get_junk_paths(include_system=True, include_graphics=True):
    paths = []
    if platform.system() == "Windows":
        # System & User Temp
        user_temp = os.environ.get('TEMP')
        if user_temp: paths.append(user_temp)
        sys_temp = "C:\\Windows\\Temp"
        if include_system and os.path.exists(sys_temp): paths.append(sys_temp)
        
        # GPU Caches (NVIDIA, AMD, Intel)
        gpu_paths = [
            "%LocalAppData%\\NVIDIA\\DXCache",
            "%LocalAppData%\\NVIDIA\\GLCache",
            "%LocalAppData%\\NVIDIA Corporation\\NV_Cache",
            "%LocalAppData%\\AMD\\DXCache",
            "%LocalAppData%\\Intel\\ShaderCache"
        ]
        for p in gpu_paths if include_graphics else ():
            expanded = os.path.expandvars(p)
            if os.path.exists(expanded):
                paths.append(expanded)
    return paths

def clean_junk(progress_callback=None, cancel_event=None, include_system=True, include_graphics=True):
    def _log(msg):
        if progress_callback: progress_callback(msg)

    files_deleted = 0
    bytes_saved = 0
    whitelist = ["steam", "epic", "unity", "unreal", "riot games", "localbackups", "discord", "spotify", "roblox", "minecraft", "hoyoverse"]
    paths = get_junk_paths(include_system, include_graphics)
    
    for path in paths:
        if cancel_event and cancel_event.is_set():
            break
        if not os.path.exists(path): continue
        _log(f"[*] Scanning: {path}")
        for root, dirs, files in os.walk(path, topdown=False):
            if cancel_event and cancel_event.is_set():
                break
            if any(w_word in root.lower() for w_word in whitelist): continue
            
            for name in files:
                if cancel_event and cancel_event.is_set():
                    break
                file_path = os.path.join(root, name)
                try:
                    size = os.path.getsize(file_path)
                    os.remove(file_path)
                    files_deleted += 1
                    bytes_saved += size
                    _log(f"[OK] Deleted: {name}")
                except OSError:
                    continue  # in use or protected
            
            for name in dirs:
                if cancel_event and cancel_event.is_set():
                    break
                dir_path = os.path.join(root, name)
                if any(w_word in dir_path.lower() for w_word in whitelist): continue
                try:
                    os.rmdir(dir_path)
                    _log(f"[OK] Removed Empty Dir: {name}")
                except OSError:
                    continue  # not empty or in use
    return files_deleted, bytes_saved
