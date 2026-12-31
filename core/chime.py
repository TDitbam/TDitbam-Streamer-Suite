"""Two soft notes: a chat message waits for permission to be read."""

import array
import functools
import io
import math
import wave

RATE = 44100
NOTES = ((880.0, 0.0), (1318.5, 0.13))  # (Hz, start in seconds)
LENGTH_S, VOLUME = 0.55, 0.3


@functools.lru_cache(maxsize=1)
def wav_bytes():
    samples = array.array("h", bytes(2 * int(RATE * LENGTH_S)))
    for index in range(len(samples)):
        value = 0.0
        for pitch, start in NOTES:
            at = index / RATE - start
            if at > 0:
                value += math.sin(2 * math.pi * pitch * at) * min(1.0, at / 0.005) * math.exp(-at * 9)
        fade = min(1.0, (len(samples) - index) / (RATE * 0.02))  # no click at the end
        samples[index] = int(32767 * VOLUME * value * fade / len(NOTES))
    data = io.BytesIO()
    with wave.open(data, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes(samples.tobytes())
    return data.getvalue()


def play(mixer):
    """Play on the speakers through a Sound channel, beside the chat voice."""
    mixer.Sound(io.BytesIO(wav_bytes())).play()
