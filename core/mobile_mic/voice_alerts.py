"""Spoken alerts of every system, using the program's gTTS voice.

Every phrase is generated once with gTTS and kept as an MP3 in the app
folder, so alerts play instantly and also work offline. ``prepare_all`` makes the
missing ones ahead of time instead of at the first alert. Playback uses
its own pygame mixer channel (``mixer.Sound``), so it never stops the chat
reader, which plays through ``mixer.music``.

These alerts are the "System TTS" of the App Settings page. They play
on the speakers; ``to_mic`` also sends them into CABLE Input (VB-CABLE), so
programs that use CABLE Output as their microphone hear them. ``enabled`` and
``to_mic`` get the phrase key: each system has its own switches (core.system_tts).

Reminders use a second ``VoiceAlerts`` with switches of their own and speak free
text (``say_text``).
"""

import hashlib
import os
import queue
import re
import threading
import time

# key -> (English, Thai)
PHRASES = {
    "usb_connected": ("Phone connected by USB", "เชื่อมต่อมือถือผ่าน USB แล้ว"),
    "wifi_connected": ("Phone connected by Wi-Fi", "เชื่อมต่อมือถือผ่าน Wi-Fi แล้ว"),
    "usb_lost_wifi": ("USB unplugged. Switched to Wi-Fi", "USB หลุด สลับไปใช้ Wi-Fi แล้ว"),
    "usb_back": ("USB is back. Switched to USB", "USB กลับมาแล้ว สลับกลับไปใช้ USB"),
    "usb_lost_no_wifi": ("USB unplugged. Wi-Fi is not available", "USB หลุด และใช้ Wi-Fi ไม่ได้"),
    "phone_lost": ("Phone disconnected", "มือถือหลุดการเชื่อมต่อ"),
    "reconnecting": ("Reconnecting to the phone", "กำลังเชื่อมต่อมือถือใหม่"),
    "wifi_ready": ("Wi-Fi backup is ready", "Wi-Fi สำรองพร้อมใช้งาน"),
    "auth_needed": ("Allow USB debugging on the phone", "กดอนุญาต USB debugging บนมือถือ"),
    "mic_started": ("Microphone started", "เริ่มไมโครโฟนแล้ว"),
    "mic_stopped": ("Microphone stopped", "หยุดไมโครโฟนแล้ว"),
    "mic_error": ("Microphone error", "ไมโครโฟนมีปัญหา"),
    "share_started": ("Screen share started", "เริ่มแชร์หน้าจอแล้ว"),
    "share_stopped": ("Screen share stopped", "หยุดแชร์หน้าจอแล้ว"),
    "share_error": ("Screen share error", "แชร์หน้าจอมีปัญหา"),
    "sound_started": ("Phone sound started", "เสียงมือถือเข้าคอมแล้ว"),
    "sound_stopped": ("Phone sound stopped", "หยุดเสียงมือถือแล้ว"),
    "sound_error": ("Phone sound error", "เสียงมือถือมีปัญหา"),
    "camera_started": ("Phone camera started", "เริ่มกล้องมือถือแล้ว"),
    "camera_stopped": ("Phone camera stopped", "หยุดกล้องมือถือแล้ว"),
    "camera_error": ("Phone camera error", "กล้องมือถือมีปัญหา"),
    "chat_started": ("Live chat bot started", "เริ่มบอทอ่านแชทแล้ว"),
    "chat_stopped": ("Live chat bot stopped", "หยุดบอทอ่านแชทแล้ว"),
    "chat_error": ("Live chat bot error", "บอทอ่านแชทมีปัญหา"),
    "optimizer_started": ("Optimizer started", "เริ่มตัวปรับแต่งระบบแล้ว"),
    "optimizer_stopped": ("Optimizer stopped", "หยุดตัวปรับแต่งระบบแล้ว"),
    "optimizer_error": ("Optimizer error", "ตัวปรับแต่งระบบมีปัญหา"),
    "optimizer_trim_stopped": ("Automatic CPU limit stopped", "ระบบปรับเพดานซีพียูหยุดทำงาน"),
    "cleanup_done": ("Junk files cleaned", "ล้างไฟล์ขยะเสร็จแล้ว"),
    "cleanup_error": ("Junk cleanup error", "ล้างไฟล์ขยะมีปัญหา"),
    "cleanup_ram_done": ("Memory cleared", "ล้างแรมเสร็จแล้ว"),
    "cleanup_ram_error": ("Memory cleanup error", "ล้างแรมมีปัญหา"),
    "timer_10": ("This computer shuts down in 10 minutes", "อีก 10 นาที คอมจะปิดเครื่อง"),
    "timer_5": ("This computer shuts down in 5 minutes", "อีก 5 นาที คอมจะปิดเครื่อง"),
    "timer_1": ("This computer shuts down in 1 minute", "อีก 1 นาที คอมจะปิดเครื่อง"),
    "timer_now": ("This computer is shutting down", "กำลังจะปิดเครื่องแล้ว"),
    "app_ready": ("Streamer Suite is ready", "โปรแกรมสตรีมเมอร์สวีทพร้อมใช้งาน"),
    "app_update": ("A new version is available", "โปรแกรมมีเวอร์ชันใหม่"),
    "app_ai_asks": ("The AI asks for permission", "เอไอขออนุญาตทำงาน"),
    "app_shortcut_error": ("A shortcut could not run", "ทางลัดทำงานไม่สำเร็จ"),
}
TEXT_CLIP = "reminder"  # file name of free-text clips
REPEAT_GAP_S = 4.0  # the same alert is not repeated within this time


def _default_synth(text, language, path):
    from gtts import gTTS

    gTTS(text=text, lang=language).save(path)


def _default_play(path, stop_event):
    from pygame import mixer

    if not mixer.get_init():
        mixer.init()
    sound = mixer.Sound(path)
    channel = sound.play()
    while channel is not None and channel.get_busy() and not stop_event.is_set():
        time.sleep(0.03)


def _default_play_to_mic(path):
    """Start ``path`` on CABLE Input; raises when VB-CABLE is missing."""
    from pygame import mixer

    from .. import cable_output

    if not mixer.get_init():
        mixer.init()
    return cable_output.play_on_cable(path, mixer)


class VoiceAlerts:
    def __init__(self, cache_dir, enabled=lambda _key: True, language=lambda: "th", log=None,
                 synth=_default_synth, play=_default_play, clock=time.monotonic,
                 to_mic=lambda _key: False, play_to_mic=_default_play_to_mic):
        self.cache_dir = cache_dir
        self._enabled = enabled
        self._language = language
        self._log = log or (lambda level, message: None)
        self._synth = synth
        self._play = play
        self._to_mic = to_mic
        self._play_to_mic = play_to_mic
        self._clock = clock
        self._queue = queue.Queue()
        self._stop = threading.Event()
        self._last = {}
        self._synth_lock = threading.Lock()
        self._thread = None
        self.spoken = []  # keys actually played (for tests and diagnostics)

    def text_for(self, key):
        english, thai = PHRASES[key]
        return thai if self._language() == "th" else english

    def say(self, key):
        """Queue alert ``key``; returns False when muted or a recent repeat."""
        if key not in PHRASES or not self._enabled(key):
            return False
        now = self._clock()
        if now - self._last.get(key, -REPEAT_GAP_S - 1) < REPEAT_GAP_S:
            return False
        self._last[key] = now
        self._ensure_thread()
        self._queue.put((key, False))
        return True

    def say_text(self, text, force=False):
        """Queue free text; ``force`` speaks it even while switched off (a test)."""
        if not text or not (force or self._enabled(text)):
            return False
        self._ensure_thread()
        self._queue.put((text, force))
        return True

    def _ensure_thread(self):
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._run, name="mobile-voice-alerts", daemon=True)
            self._thread.start()

    def _path_for(self, key):
        if key in PHRASES:
            name, text, language = key, self.text_for(key), "th" if self._language() == "th" else "en"
        else:  # free text: the voice follows the letters, not the app language
            name, text, language = TEXT_CLIP, key, "th" if re.search("[\u0e00-\u0e7f]", key) else "en"
        digest = hashlib.sha1(f"{language}|{text}".encode("utf-8")).hexdigest()[:16]
        return os.path.join(self.cache_dir, f"{name}-{language}-{digest}.mp3"), text, language

    def prepare(self, key):
        """Generate the clip unless it is cached, so it also plays offline. Returns its path."""
        path, text, language = self._path_for(key)
        with self._synth_lock:
            if not os.path.isfile(path):
                os.makedirs(self.cache_dir, exist_ok=True)
                partial = path + ".part"
                self._synth(text, language, partial)
                os.replace(partial, path)
        return path

    def prepare_all(self):
        """Make every missing clip of the systems that are switched on. Returns how many were made."""
        made = 0
        for key in PHRASES:
            if self._stop.is_set():
                break
            if self._enabled(key) and not os.path.isfile(self._path_for(key)[0]):
                try:
                    self.prepare(key)
                except Exception as error:  # offline: the next start tries again
                    self._log("info", f"System TTS clips could not be made ahead of time: {error}")
                    break
                made += 1
        if made:
            self._log("info", f"System TTS: {made} alert clips made and kept")
        return made

    def forget_texts(self, keep):
        """Remove the clips of texts that are no longer in ``keep``."""
        wanted = {os.path.basename(self._path_for(text)[0]) for text in keep}
        for name in os.listdir(self.cache_dir) if os.path.isdir(self.cache_dir) else ():
            if name.startswith(TEXT_CLIP + "-") and name not in wanted:
                try:
                    os.remove(os.path.join(self.cache_dir, name))
                except OSError:
                    pass  # playing right now

    def speak_now(self, key):
        """Generate (if needed) and play one alert on the calling thread."""
        path = self.prepare(key)
        clip = self._start_mic_clip(path) if self._to_mic(key) else None
        try:
            self._play(path, self._stop)
            while clip is not None and not clip.done() and not self._stop.is_set():
                time.sleep(0.03)
        finally:
            if clip is not None:
                clip.close()
        self.spoken.append(key)

    def _start_mic_clip(self, path):
        """The alert playing into the microphone, or None: the speakers still play it."""
        try:
            return self._play_to_mic(path)
        except Exception as error:
            self._log("warning", f"System TTS could not play into the microphone: {error}")
            return None

    def _run(self):
        while not self._stop.is_set():
            try:
                key, forced = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue
            if not (forced or self._enabled(key)):  # turned off while it waited
                continue
            try:
                self.speak_now(key)
            except Exception as error:  # no internet for gTTS, no audio device...
                self._log("warning", f"Voice alert '{key}' could not play: {error}")

    def shutdown(self):
        self._stop.set()
