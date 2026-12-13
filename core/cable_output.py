"""Play a TTS clip into a virtual microphone ("CABLE Input" of VB-CABLE).

Programs that use "CABLE Output" as their microphone (Discord, games, OBS)
then hear the voice. Windows mixes every sound sent to CABLE Input, so the
phone microphone (scrcpy) and these clips can play at the same time.

Playback uses the classic Windows waveOut API (winmm, part of every Windows):
the whole clip is handed to Windows in one buffer, so no Python code runs on
an audio thread. The clip is decoded with pygame's mixer, which the TTS engine
already uses, so every voice provider (mp3 or wav) works.
"""

import ctypes
import os
import threading

CABLE_NAME = "cable input"
WAVE_FORMAT_PCM = 1
WAVE_FORMAT_IEEE_FLOAT = 3
WHDR_DONE = 0x00000001
MMSYSERR_NOERROR = 0


class CableOutputError(Exception):
    """The virtual cable is missing or the clip cannot be played on it."""


if os.name == "nt":
    from ctypes import wintypes

    class WAVEOUTCAPSW(ctypes.Structure):
        _fields_ = [("wMid", wintypes.WORD), ("wPid", wintypes.WORD), ("vDriverVersion", wintypes.UINT),
                    ("szPname", wintypes.WCHAR * 32), ("dwFormats", wintypes.DWORD),
                    ("wChannels", wintypes.WORD), ("wReserved1", wintypes.WORD), ("dwSupport", wintypes.DWORD)]

    class WAVEFORMATEX(ctypes.Structure):
        _fields_ = [("wFormatTag", wintypes.WORD), ("nChannels", wintypes.WORD),
                    ("nSamplesPerSec", wintypes.DWORD), ("nAvgBytesPerSec", wintypes.DWORD),
                    ("nBlockAlign", wintypes.WORD), ("wBitsPerSample", wintypes.WORD), ("cbSize", wintypes.WORD)]

    class WAVEHDR(ctypes.Structure):
        pass

    WAVEHDR._fields_ = [("lpData", ctypes.c_void_p), ("dwBufferLength", wintypes.DWORD),
                        ("dwBytesRecorded", wintypes.DWORD), ("dwUser", ctypes.c_size_t),
                        ("dwFlags", wintypes.DWORD), ("dwLoops", wintypes.DWORD),
                        ("lpNext", ctypes.POINTER(WAVEHDR)), ("reserved", ctypes.c_size_t)]

    _winmm = ctypes.WinDLL("winmm")
    _winmm.waveOutGetNumDevs.restype = wintypes.UINT
    _winmm.waveOutGetDevCapsW.argtypes = [ctypes.c_size_t, ctypes.POINTER(WAVEOUTCAPSW), wintypes.UINT]
    _winmm.waveOutOpen.argtypes = [ctypes.POINTER(wintypes.HANDLE), wintypes.UINT, ctypes.POINTER(WAVEFORMATEX),
                                   ctypes.c_size_t, ctypes.c_size_t, wintypes.DWORD]
    for _name in ("waveOutPrepareHeader", "waveOutUnprepareHeader", "waveOutWrite"):
        getattr(_winmm, _name).argtypes = [wintypes.HANDLE, ctypes.POINTER(WAVEHDR), wintypes.UINT]
    _winmm.waveOutReset.argtypes = [wintypes.HANDLE]
    _winmm.waveOutClose.argtypes = [wintypes.HANDLE]
else:  # pragma: no cover - the app is Windows-only
    _winmm = None


def output_devices():
    """Names of the waveOut playback devices (Windows cuts them to 31 characters)."""
    if _winmm is None:
        return []
    names = []
    for index in range(_winmm.waveOutGetNumDevs()):
        caps = WAVEOUTCAPSW()
        if _winmm.waveOutGetDevCapsW(index, ctypes.byref(caps), ctypes.sizeof(caps)) == MMSYSERR_NOERROR:
            names.append(caps.szPname)
        else:
            names.append("")
    return names


def find_cable(devices=None):
    """Index of the "CABLE Input" playback device, or None when VB-CABLE is not installed."""
    for index, name in enumerate(output_devices() if devices is None else devices):
        if CABLE_NAME in (name or "").lower():
            return index
    return None


def pcm_format(mixer_init):
    """WAVEFORMATEX values for pygame's ``mixer.get_init()`` -> (tag, bits)."""
    _frequency, size, _channels = mixer_init
    if size in (-16, 16):
        return WAVE_FORMAT_PCM, 16
    if size == 8:
        return WAVE_FORMAT_PCM, 8
    if size in (32, -32):
        return WAVE_FORMAT_IEEE_FLOAT, 32
    raise CableOutputError(f"Unsupported mixer sample format: {size}")


def decode_clip(path, mixer):
    """Decode an mp3/wav file to raw samples in the mixer's format."""
    init = mixer.get_init()
    if not init:
        raise CableOutputError("The audio mixer is not running")
    return mixer.Sound(path).get_raw(), init


class CableClip:
    """One clip playing on the cable. Poll ``done()``; always ``close()``."""

    def __init__(self, device_index, data, mixer_init):
        if _winmm is None:
            raise CableOutputError("Virtual microphone output needs Windows")
        frequency, _size, channels = mixer_init
        tag, bits = pcm_format(mixer_init)
        block = channels * bits // 8
        fmt = WAVEFORMATEX(tag, channels, frequency, frequency * block, block, bits, 0)
        self._buffer = ctypes.create_string_buffer(data, len(data))
        self._header = WAVEHDR()
        self._header.lpData = ctypes.cast(self._buffer, ctypes.c_void_p)
        self._header.dwBufferLength = len(data)
        self._handle = wintypes.HANDLE()
        self._lock = threading.Lock()
        self._prepared = False
        result = _winmm.waveOutOpen(ctypes.byref(self._handle), device_index, ctypes.byref(fmt), 0, 0, 0)
        if result != MMSYSERR_NOERROR:
            self._handle = None
            raise CableOutputError(f"Could not open CABLE Input (waveOut error {result})")
        try:
            self._check(_winmm.waveOutPrepareHeader(self._handle, ctypes.byref(self._header),
                                                    ctypes.sizeof(self._header)), "prepare")
            self._prepared = True
            self._check(_winmm.waveOutWrite(self._handle, ctypes.byref(self._header),
                                            ctypes.sizeof(self._header)), "write")
        except CableOutputError:
            self.close()
            raise

    @staticmethod
    def _check(result, step):
        if result != MMSYSERR_NOERROR:
            raise CableOutputError(f"CABLE Input {step} failed (waveOut error {result})")

    def done(self):
        with self._lock:
            return self._handle is None or bool(self._header.dwFlags & WHDR_DONE)

    def close(self):
        """Stop (if still playing) and release the device."""
        with self._lock:
            if self._handle is None:
                return
            _winmm.waveOutReset(self._handle)  # returns the buffer at once
            if self._prepared:
                _winmm.waveOutUnprepareHeader(self._handle, ctypes.byref(self._header), ctypes.sizeof(self._header))
                self._prepared = False
            _winmm.waveOutClose(self._handle)
            self._handle = None


def play_on_cable(path, mixer, device_index=None):
    """Start ``path`` on CABLE Input and return the playing ``CableClip``."""
    if device_index is None:
        device_index = find_cable()
    if device_index is None:
        raise CableOutputError("VB-CABLE (CABLE Input) is not installed")
    data, init = decode_clip(path, mixer)
    return CableClip(device_index, data, init)
