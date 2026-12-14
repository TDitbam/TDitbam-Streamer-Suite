import os
import time
import queue
import threading
import asyncio
import re
import traceback
import base64
import json
import wave
import urllib.error
import urllib.request
from typing import Dict, Any, Optional

import edge_tts
from deep_translator import GoogleTranslator
from pygame import mixer
from gtts import gTTS

from . import cable_output, local_ai
from .chat_filter import parse_filter, profanity_file_path
from .app_logger import get_logger, get_app_dir
from .thai_separator import TranslationRateLimiter, translate_mixed_text
from .collectors.yt_chat import youtube_collector
from .collectors.twitch_chat import twitch_collector
from .collectors.tiktok_chat import tiktok_collector

logger = get_logger("Engine")
EMOJI_SHORTCODE_PATTERN = re.compile(r"(?<![\w:]):[^\s:]+:(?![\w:])")

class ChatTTSEngine:
    def __init__(self):
        self.is_running = False
        self.current_session_id = 0
        self.msg_queue = queue.Queue(maxsize=100)
        self.audio_queue = queue.Queue(maxsize=100)
        self.seen_messages = set()
        self.max_seen_messages = 500
        self.last_spoken_author = None
        self.threads = []
        self._lifecycle_lock = threading.RLock()
        self._mixer_lock = threading.Lock()
        self._session_stop_event = threading.Event()
        
        # ใช้ AppData แทนโฟลเดอร์ปัจจุบัน
        app_dir = get_app_dir()
        self.msg_dir = os.path.join(app_dir, "msg_queue")
        self.audio_dir = os.path.join(app_dir, "temp_audio")
        # Typed "speak into the microphone" clips; separate from audio_dir,
        # which every chat start/stop empties.
        self.mic_audio_dir = os.path.join(app_dir, "mic_audio")
        
        self._ensure_directories()
        
        self.voice = "th-TH-PremwadeeNeural"
        self.voice_provider = "edge"
        self.gtts_language = "th"
        self.gemini_api_key = ""
        self.gemini_model = "gemini-3.1-flash-tts-preview"
        self.gemini_voice = "Kore"
        self.gemini_style = "Read the transcript naturally and clearly."
        self.openai_api_key = ""
        self.openai_model = "tts-1"
        self.openai_voice = "alloy"
        self.openai_instructions = "Speak naturally and clearly."
        self.openai_speed = 1.0
        # The Edge service is network-backed and can occasionally leave a
        # websocket connection pending indefinitely. Keep a failed message
        # from blocking the generator worker forever.
        self.edge_tts_timeout = 4.0
        self.delay_per_char = 0.01
        self.max_delay = 0.5
        self.speaker_change_delay = 0.25
        self.auto_translate = False
        self.translator = GoogleTranslator(source='auto', target='th')
        self.translation_rate_limiter = TranslationRateLimiter()
        # "google" (online, default) or "ollama" (offline, local model).
        self.translate_provider = "google"
        self.local_translator = local_ai.OllamaTranslator()
        
        # Profanity Filter
        self.profanity_enabled = False
        self.profanity_list = []
        self._load_profanity_list()

        # TTS into the virtual microphone (VB-CABLE "CABLE Input").
        self.tts_to_mic = False       # chat voice also goes into the microphone
        self.tts_mic_monitor = True   # ...and still plays on the speakers
        self._cable_warned = False
        self._mic_queue = queue.Queue(maxsize=20)
        self._mic_thread = None
        self._mic_generation = 0
        self._mic_clip = None
        self._mic_working = False
        self._mic_lock = threading.Lock()
        
    def _clear_queues(self):
        """Empty both message and audio queues."""
        while not self.msg_queue.empty():
            try: self.msg_queue.get_nowait()
            except queue.Empty: break
            
        while not self.audio_queue.empty():
            try: self.audio_queue.get_nowait()
            except queue.Empty: break
        logger.info("Queues cleared.")

    def _apply_translate_config(self, config_dict):
        if "translate_provider" in config_dict:
            provider = str(config_dict["translate_provider"]).strip().lower()
            self.translate_provider = "ollama" if provider == "ollama" else "google"
        if "ollama_model" in config_dict or "ollama_url" in config_dict:
            self.local_translator.configure(
                model=str(config_dict.get("ollama_model") or "").strip() or None,
                url=str(config_dict.get("ollama_url") or "").strip() or None,
            )

    def _load_profanity_list(self):
        """Load profanity list from file."""
        self.profanity_file = profanity_file_path()
        if os.path.exists(self.profanity_file):
            try:
                with open(self.profanity_file, "r", encoding="utf-8-sig") as f:
                    self.profanity_list = parse_filter(f.read())
                logger.info(f"Loaded {len(self.profanity_list)} profanity words.")
            except Exception as e:
                logger.error(f"Failed to load profanity list: {e}")
        else:
            self.profanity_list = []

    def _ensure_directories(self):
        """Create necessary directories if they don't exist."""
        for d in [self.msg_dir, self.audio_dir, self.mic_audio_dir]:
            if not os.path.exists(d): 
                os.makedirs(d)

    def _init_mixer(self):
        """Initialize pygame mixer only when a chat session needs audio."""
        if mixer.get_init():
            return
        try:
            mixer.init()
        except Exception as e:
            logger.error(f"Failed to initialize pygame mixer: {e}")
            raise RuntimeError(f"Audio system unavailable: {e}") from e

    def _cleanup_temp_files(self):
        """Remove old files from transient directories."""
        logger.info("Cleaning up old files...")
        for d in [self.msg_dir, self.audio_dir]:
            if os.path.exists(d):
                for f in os.listdir(d):
                    try: 
                        # Mandatory for Windows: check if it's an mp3 and ensure mixer is unloaded elsewhere
                        os.remove(os.path.join(d, f))
                    except Exception as e: 
                        logger.debug(f"Could not remove {f}: {e}")

    def extract_video_id(self, url_or_id: str) -> str:
        """Extract YouTube video ID from URL or return raw ID."""
        patterns = [
            r"v=([a-zA-Z0-9_-]{11})", 
            r"youtu\.be/([a-zA-Z0-9_-]{11})", 
            r"live/([a-zA-Z0-9_-]{11})",
            r"video/([a-zA-Z0-9_-]{11})/livestreaming"
        ]
        for p in patterns:
            m = re.search(p, url_or_id)
            if m: return m.group(1)
        return url_or_id.strip()

    def _process_message(self, data: Any) -> Optional[str]:
        """Filter, translate and format the incoming message."""
        if isinstance(data, str):
            return self._strip_emoji_shortcodes(data) or None
            
        author = data.get("author", "Unknown")
        message = self._strip_emoji_shortcodes(data.get("message", ""))
        if not message:
            logger.debug(f"Message from {author} contained only emoji shortcodes, skipped.")
            return None

        # Profanity Filter
        if self.profanity_enabled:
            msg_lower = message.lower()
            for word in self.profanity_list:
                if word in msg_lower:
                    logger.warning(f"Message from {author} blocked by profanity filter.")
                    return None

        # Length Filter
        if len(message) > 200:
            logger.warning(f"Message too long from {author}, skipped.")
            return None

        # Duplicate Filter
        msg_id = f"{author}:{message}"
        if msg_id in self.seen_messages:
            return None
        
        self.seen_messages.add(msg_id)
        if len(self.seen_messages) > self.max_seen_messages:
            self.seen_messages.clear()
            
        # Translation using Thai separator to handle mixed English-Thai text
        if self.auto_translate:
            try:
                if self.translate_provider == "ollama":
                    translate_chunk = self.local_translator.translate
                else:
                    translate_chunk = lambda chunk: self.translation_rate_limiter.translate(
                        self.translator, chunk
                    )
                translated = translate_mixed_text(message, self.translator, translate_chunk)
                if translated != message:
                    logger.info(f"Translated: {message} -> {translated}")
                    message = translated
            except Exception as te:
                logger.error(f"Translation Error: {te}")
        
        if author == self.last_spoken_author:
            return message

        self.last_spoken_author = author
        return f"{author} พูดว่า {message}"

    @staticmethod
    def _strip_emoji_shortcodes(text: str) -> str:
        """Remove standalone :emoji: style tokens before sending text to TTS."""
        without_shortcodes = EMOJI_SHORTCODE_PATTERN.sub(" ", text)
        return re.sub(r"\s+", " ", without_shortcodes).strip()

    def _prepare_message(self, data: Any):
        """Return processed speech text and whether this message changes speaker."""
        previous_author = self.last_spoken_author
        processed_text = self._process_message(data)
        if not processed_text:
            return None

        speaker_changed = (
            previous_author is not None
            and not isinstance(data, str)
            and self.last_spoken_author != previous_author
        )
        return processed_text, speaker_changed

    @staticmethod
    def _coerce_speaker_change_delay(value: Any, default: float = 0.25) -> float:
        """Convert the configured delay to a safe range that cannot stall chat."""
        try:
            return max(0.0, min(float(value), 0.5))
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _coerce_playback_delay(value: Any, default: float, maximum: float) -> float:
        """Keep user-configured playback pauses within a responsive range."""
        try:
            return max(0.0, min(float(value), maximum))
        except (TypeError, ValueError):
            return default

    def _save_gtts(self, text: str, path: str):
        gTTS(text=text, lang=self.gtts_language).save(path)

    async def _save_edge_tts(self, text: str, path: str):
        """Save Edge speech, limiting the time spent on a stalled request."""
        communicate = edge_tts.Communicate(text, self.voice)
        await asyncio.wait_for(communicate.save(path), timeout=self.edge_tts_timeout)

    @staticmethod
    def _is_edge_auth_error(error: Exception) -> bool:
        """Return whether Edge rejected the request instead of having a transient error."""
        return getattr(error, "status", None) in (401, 403)

    def _save_gemini_tts(self, text: str, path: str):
        """Generate 24 kHz mono PCM with Gemini and wrap it in a WAV file."""
        api_key = self.gemini_api_key.strip() or os.environ.get("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise ValueError("Gemini API key is required when Gemini Voice is selected.")

        prompt = f"{self.gemini_style.strip()}\n\n### TRANSCRIPT\n{text}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {
                        "prebuiltVoiceConfig": {"voiceName": self.gemini_voice}
                    }
                },
            },
        }
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.gemini_model}:generateContent"
        )
        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                result = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Gemini API HTTP {error.code}: {detail[:500]}") from error

        try:
            encoded_audio = result["candidates"][0]["content"]["parts"][0]["inlineData"]["data"]
            pcm_audio = base64.b64decode(encoded_audio)
        except (KeyError, IndexError, TypeError, ValueError) as error:
            raise RuntimeError("Gemini API returned no audio data.") from error

        with wave.open(path, "wb") as wav_file:
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(24000)
            wav_file.writeframes(pcm_audio)

    def _save_openai_tts(self, text: str, path: str):
        """Generate an MP3 through OpenAI's Audio Speech API."""
        api_key = self.openai_api_key.strip() or os.environ.get("OPENAI_API_KEY", "").strip()
        if not api_key:
            raise ValueError("OpenAI API key is required when OpenAI Voice is selected.")

        payload = {
            "model": self.openai_model,
            "voice": self.openai_voice,
            "input": text,
            "response_format": "mp3",
            "speed": max(0.25, min(float(self.openai_speed), 4.0)),
        }
        # Style instructions are supported by GPT-4o mini TTS, but not by
        # the classic tts-1 models.
        if self.openai_model.startswith("gpt-4o-mini-tts") and self.openai_instructions.strip():
            payload["instructions"] = self.openai_instructions.strip()

        request = urllib.request.Request(
            "https://api.openai.com/v1/audio/speech",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                audio = response.read()
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"OpenAI API HTTP {error.code}: {detail[:500]}") from error
        if not audio:
            raise RuntimeError("OpenAI API returned no audio data.")
        with open(path, "wb") as audio_file:
            audio_file.write(audio)

    async def _generate_audio(self, text: str, path: str):
        """Generate audio using the selected provider with bounded retries."""
        max_retries = 2
        retry_delay = 1.0
        
        for attempt in range(max_retries):
            try:
                # Add a small delay between retries to avoid rate limits
                if attempt > 0:
                    await asyncio.sleep(retry_delay * attempt)
                
                if self.voice_provider == "gemini":
                    await asyncio.to_thread(self._save_gemini_tts, text, path)
                elif self.voice_provider == "openai":
                    await asyncio.to_thread(self._save_openai_tts, text, path)
                elif self.voice_provider == "gtts":
                    await asyncio.to_thread(self._save_gtts, text, path)
                else:
                    await self._save_edge_tts(text, path)
                return # Success
            except Exception as e:
                logger.warning(f"{self.voice_provider} TTS attempt {attempt + 1} failed: {e}")
                if self.voice_provider == "edge" and self._is_edge_auth_error(e):
                    logger.warning("Edge TTS rejected authentication; using gTTS fallback immediately.")
                    await asyncio.to_thread(self._save_gtts, text, path)
                    return
                if attempt == max_retries - 1:
                    if self.voice_provider in ("gtts", "gemini", "openai"):
                        raise
                    logger.warning(f"All {self.voice_provider} attempts failed, using gTTS fallback.")
                    try:
                        await asyncio.to_thread(self._save_gtts, text, path)
                    except Exception as ge:
                        logger.error(f"gTTS fallback also failed: {ge}")
                        raise ge

    def _session_is_active(self, session_id: int, stop_event: threading.Event) -> bool:
        """Return True only while this exact engine session still owns the engine."""
        return (
            self.is_running
            and not stop_event.is_set()
            and session_id == self.current_session_id
        )

    def _remaining_playback_delay(
        self, previous_char_count: int, speaker_changed: bool, elapsed: float
    ) -> float:
        message_delay = min(previous_char_count * self.delay_per_char, self.max_delay)
        speaker_delay = self.speaker_change_delay if speaker_changed else 0.0
        return max(0.0, max(message_delay, speaker_delay) - elapsed)

    async def generator_task(self, session_id: int, stop_event, msg_queue, audio_queue):
        """Main generator loop: process messages and generate audio."""
        logger.info(f"Generator started (Session: {session_id}, Voice: {self.voice})")
        while self._session_is_active(session_id, stop_event):
            try:
                try:
                    data = msg_queue.get(timeout=0.2)
                except queue.Empty:
                    continue

                prepared_message = self._prepare_message(data)
                if not prepared_message:
                    continue
                processed_text, speaker_changed = prepared_message

                logger.info(f"Processing: {processed_text}")
                extension = ".wav" if self.voice_provider == "gemini" else ".mp3"
                path = os.path.join(self.audio_dir, f"session_{session_id}_{time.time_ns()}{extension}")
                
                try:
                    await self._generate_audio(processed_text, path)
                    # Double check session before putting to queue
                    if self._session_is_active(session_id, stop_event):
                        audio_queue.put(
                            (path, len(processed_text), speaker_changed), timeout=1.0
                        )
                    else:
                        if os.path.exists(path): os.remove(path)
                except queue.Full:
                    logger.warning("Audio queue full, dropping message.")
                    if os.path.exists(path): os.remove(path)
                except Exception as ge:
                    logger.error(f"Audio Generation Error: {ge}")
                    continue

            except Exception as e:
                logger.exception(f"Generator Error: {e}")
                await asyncio.sleep(1)
        logger.info(f"Generator stopped (Session: {session_id})")

    def player_loop(self, session_id: int, stop_event, audio_queue):
        """Main player loop: play generated audio files."""
        logger.info(f"Player started (Session: {session_id})")
        previous_finished_at = None
        previous_char_count = 0
        while self._session_is_active(session_id, stop_event):
            try:
                try:
                    path, char_count, speaker_changed = audio_queue.get(timeout=0.2)
                except queue.Empty:
                    continue

                if os.path.exists(path):
                    try:
                        # Time spent waiting for the next clip already counts as silence.
                        if previous_finished_at is not None and audio_queue.empty():
                            remaining = self._remaining_playback_delay(
                                previous_char_count,
                                speaker_changed,
                                time.monotonic() - previous_finished_at,
                            )
                            if remaining > 0 and stop_event.wait(remaining):
                                continue

                        # Only one session may own pygame's process-global
                        # music channel. This also makes stop() wait until the
                        # previous player has fully released it.
                        with self._mixer_lock:
                            if not self._session_is_active(session_id, stop_event):
                                continue
                            logger.info(f"Playing: {path}")
                            self._play_chat_clip(path, lambda: self._session_is_active(session_id, stop_event),
                                                 stop_event)
                        previous_finished_at = time.monotonic()
                        previous_char_count = char_count
                    except Exception as e: 
                        logger.error(f"Play Error: {e}")
                    finally:
                        try:
                            if os.path.exists(path): os.remove(path)
                        except OSError as e:
                            logger.debug(f"Could not remove {path}: {e}")
            except Exception as e: 
                logger.exception(f"Player Loop Error: {e}")
        logger.info(f"Player stopped (Session: {session_id})")

    def _start_cable_clip(self, path):
        """Start ``path`` on CABLE Input; None (logged once) when that fails."""
        try:
            clip = cable_output.play_on_cable(path, mixer)
        except Exception as error:
            if not self._cable_warned:
                logger.warning(f"Voice to microphone unavailable: {error}")
                self._cable_warned = True
            return None
        self._cable_warned = False
        return clip

    def _play_chat_clip(self, path, active, waiter):
        """Play one chat clip on the speakers and/or into the microphone.

        Without VB-CABLE the clip still plays on the speakers."""
        clip = self._start_cable_clip(path) if self.tts_to_mic else None
        speakers = clip is None or self.tts_mic_monitor
        try:
            if speakers:
                mixer.music.load(path)
                mixer.music.play()
            while active() and ((speakers and mixer.music.get_busy()) or (clip is not None and not clip.done())):
                waiter.wait(0.02)
        finally:
            if speakers:
                mixer.music.stop()
                mixer.music.unload()
            if clip is not None:
                clip.close()

    # ----- typed text spoken into the microphone -----

    def speak_to_mic(self, text: str) -> bool:
        """Queue typed text to be spoken into CABLE Input with the current voice."""
        return self._queue_speech(text, "mic")

    def speak_aloud(self, text: str) -> bool:
        """Queue text to be spoken on the speakers only (AI Assistant answers)."""
        return self._queue_speech(text, "speakers")

    def _queue_speech(self, text, target):
        text = (text or "").strip()
        if not text:
            return False
        with self._mic_lock:
            generation = self._mic_generation
            try:
                self._mic_queue.put_nowait((generation, text, target))
            except queue.Full:
                logger.warning("Voice to microphone: too many messages waiting, skipped.")
                return False
            if self._mic_thread is None or not self._mic_thread.is_alive():
                self._mic_thread = threading.Thread(target=self._mic_worker, name="tts-to-mic", daemon=True)
                self._mic_thread.start()
        return True

    def stop_mic_speech(self):
        """Drop waiting typed messages and stop the one playing."""
        with self._mic_lock:
            self._mic_generation += 1
            clip, self._mic_clip = self._mic_clip, None
        while True:
            try:
                self._mic_queue.get_nowait()
            except queue.Empty:
                break
        if clip is not None:
            clip.close()

    def mic_speech_busy(self) -> bool:
        return self._mic_working or not self._mic_queue.empty()

    def _mic_current(self, generation):
        return generation == self._mic_generation

    def _mic_worker(self):
        while True:
            try:
                generation, text, target = self._mic_queue.get(timeout=30)
            except queue.Empty:
                with self._mic_lock:
                    if self._mic_queue.empty():
                        self._mic_thread = None
                        return
                continue
            if not self._mic_current(generation):
                continue
            self._mic_working = True
            try:
                self._speak_one(generation, text, target)
            finally:
                self._mic_working = False

    def _speak_one(self, generation, text, target="mic"):
        extension = ".wav" if self.voice_provider == "gemini" else ".mp3"
        path = os.path.join(self.mic_audio_dir, f"mic_{time.time_ns()}{extension}")
        try:
            os.makedirs(self.mic_audio_dir, exist_ok=True)
            asyncio.run(self._generate_audio(text, path))
            if not self._mic_current(generation):
                return
            self._init_mixer()
            if target == "speakers":
                self._play_on_speakers(path, generation)
            else:
                self._play_mic_clip(path, generation)
        except Exception as error:
            logger.error(f"Speaking typed text failed ({target}): {error}")
        finally:
            try:
                if os.path.exists(path):
                    os.remove(path)
            except OSError as error:
                logger.debug(f"Could not remove {path}: {error}")

    def _play_on_speakers(self, path, generation):
        # A Sound channel, not mixer.music: the chat reader keeps its own.
        channel = mixer.Sound(path).play()
        try:
            while self._mic_current(generation) and channel is not None and channel.get_busy():
                time.sleep(0.02)
        finally:
            if channel is not None:
                channel.stop()

    def _play_mic_clip(self, path, generation):
        clip = cable_output.play_on_cable(path, mixer)  # raises when VB-CABLE is missing
        with self._mic_lock:
            if not self._mic_current(generation):
                clip.close()
                return
            self._mic_clip = clip
        logger.info("Speaking into the microphone (CABLE Input)")
        channel = None
        if self.tts_mic_monitor:
            # A Sound channel, not mixer.music: the chat reader keeps its own.
            channel = mixer.Sound(path).play()
        try:
            while self._mic_current(generation) and (not clip.done() or (channel is not None and channel.get_busy())):
                time.sleep(0.02)
        finally:
            if channel is not None:
                channel.stop()
            clip.close()
            with self._mic_lock:
                if self._mic_clip is clip:
                    self._mic_clip = None

    def start(self, config_dict: Dict[str, Any]):
        """Initialize and start all engine components and collectors."""
        with self._lifecycle_lock:
            if self.is_running:
                self._stop_locked()

            # Queues belong to exactly one session. A collector left waiting
            # on network I/O may wake after stop, but can then only write to
            # its retired queue, never into the new session.
            self.msg_queue = queue.Queue(maxsize=100)
            self.audio_queue = queue.Queue(maxsize=100)
            self._session_stop_event = threading.Event()
            msg_queue = self.msg_queue
            audio_queue = self.audio_queue
            stop_event = self._session_stop_event
            self.seen_messages.clear()
            self.last_spoken_author = None
            self.is_running = True
            self.current_session_id += 1
            current_sid = self.current_session_id

            # Keep setup inside the lifecycle lock so Stop cannot invalidate
            # a half-built session while its worker list is being created.
            self.voice = config_dict.get("voice", "th-TH-PremwadeeNeural")
            self.voice_provider = config_dict.get("voice_provider", "edge")
            self.gtts_language = config_dict.get("gtts_language", "th")
            self.gemini_api_key = config_dict.get("gemini_api_key", "")
            self.gemini_model = config_dict.get("gemini_model", "gemini-3.1-flash-tts-preview")
            self.gemini_voice = config_dict.get("gemini_voice", "Kore")
            self.gemini_style = config_dict.get("gemini_style", "Read the transcript naturally and clearly.")
            self.openai_api_key = config_dict.get("openai_api_key", "")
            self.openai_model = config_dict.get("openai_model", "tts-1")
            self.openai_voice = config_dict.get("openai_voice", "alloy")
            self.openai_instructions = config_dict.get("openai_instructions", "Speak naturally and clearly.")
            self.openai_speed = float(config_dict.get("openai_speed", 1.0))
            self.delay_per_char = self._coerce_playback_delay(
                config_dict.get("delay_per_char", 0.01), 0.01, 0.01
            )
            self.max_delay = self._coerce_playback_delay(
                config_dict.get("max_delay", 0.5), 0.5, 0.5
            )
            self.speaker_change_delay = self._coerce_speaker_change_delay(
                config_dict.get("speaker_change_delay", 0.25)
            )
            self.auto_translate = str(config_dict.get("auto_translate")) == "True"
            self._apply_translate_config(config_dict)
            self.profanity_enabled = str(config_dict.get("profanity_enabled")) == "True"
            self.tts_to_mic = str(config_dict.get("tts_to_mic")) == "True"
            self.tts_mic_monitor = str(config_dict.get("tts_mic_monitor", "True")) == "True"

            logger.info(f"Starting Engine Session {current_sid}...")
            logger.info(f"Config: Voice={self.voice}, AutoTranslate={self.auto_translate}, Profanity={self.profanity_enabled}")

            try:
                self._init_mixer()
                self._cleanup_temp_files()
                self._load_profanity_list()
                
                # Every worker captures the immutable ID, cancellation event,
                # and queues belonging to this session.
                self.threads = [
                    threading.Thread(target=lambda: asyncio.run(self.generator_task(current_sid, stop_event, msg_queue, audio_queue)), daemon=True),
                    threading.Thread(target=lambda: self.player_loop(current_sid, stop_event, audio_queue), daemon=True)
                ]

                is_running_check = lambda: self._session_is_active(current_sid, stop_event)
                
                if str(config_dict.get("yt_enabled")) == "True" and config_dict.get("yt_id"):
                    vid = self.extract_video_id(config_dict.get("yt_id", ""))
                    self.threads.append(threading.Thread(
                        target=youtube_collector,
                        args=(vid, msg_queue, stop_event),
                        daemon=True
                    ))
                    
                if str(config_dict.get("tw_enabled")) == "True" and config_dict.get("tw_channel"):
                    channel = config_dict.get("tw_channel", "")
                    self.threads.append(threading.Thread(
                        target=twitch_collector,
                        args=(channel, msg_queue, is_running_check),
                        daemon=True
                    ))

                if str(config_dict.get("tk_enabled")) == "True" and config_dict.get("tk_username"):
                    username = config_dict.get("tk_username", "")
                    self.threads.append(threading.Thread(
                        target=tiktok_collector,
                        args=(username, msg_queue, is_running_check),
                        daemon=True
                    ))

                for t in self.threads:
                    t.start()
                logger.info(f"Engine session {current_sid} started with {len(self.threads)-2} collectors")
            except Exception as e:
                logger.error(f"Failed to start engine: {e}\n{traceback.format_exc()}")
                self._stop_locked()
                raise

    def stop(self):
        """Stop all engine components."""
        with self._lifecycle_lock:
            self._stop_locked()

    def _stop_locked(self):
        """Stop the active session while the lifecycle lock is held."""
        old_threads = list(self.threads)
        self.is_running = False
        self._session_stop_event.set()
        # The cancellation event invalidates this session immediately. Keep
        # the numeric ID unchanged on Stop so logs count actual starts as
        # Session 1, 2, 3... instead of skipping every other number.
        self._clear_queues()
        self.seen_messages.clear()
        self.last_spoken_author = None

        # Wait for any active player to observe cancellation and release
        # pygame before a subsequent start can create another player.
        with self._mixer_lock:
            try:
                mixer.music.stop()
                mixer.music.unload()
            except Exception as e:  # pygame.error when the mixer never started
                logger.debug(f"Mixer stop skipped: {e}")

        # Give cooperative workers a bounded grace period. Network libraries
        # may remain blocked, so session isolation remains the final barrier.
        deadline = time.monotonic() + 1.0
        current_thread = threading.current_thread()
        for worker in old_threads:
            if worker is current_thread or not worker.is_alive():
                continue
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            worker.join(remaining)

        lingering = sum(t.is_alive() for t in old_threads)
        self.threads = []
        self._cleanup_temp_files()
        if lingering:
            logger.warning(f"Session invalidated; {lingering} network worker(s) still shutting down in isolation.")
        logger.info("Engine session stopped and cleared.")

    def update_config(self, config_dict: Dict[str, Any]):
        """Update engine configuration in real-time."""
        try:
            if "voice" in config_dict:
                self.voice = config_dict["voice"]
            if "voice_provider" in config_dict:
                self.voice_provider = config_dict["voice_provider"]
            if "gtts_language" in config_dict:
                self.gtts_language = config_dict["gtts_language"]
            if "gemini_api_key" in config_dict:
                self.gemini_api_key = config_dict["gemini_api_key"]
            if "gemini_model" in config_dict:
                self.gemini_model = config_dict["gemini_model"]
            if "gemini_voice" in config_dict:
                self.gemini_voice = config_dict["gemini_voice"]
            if "gemini_style" in config_dict:
                self.gemini_style = config_dict["gemini_style"]
            if "openai_api_key" in config_dict:
                self.openai_api_key = config_dict["openai_api_key"]
            if "openai_model" in config_dict:
                self.openai_model = config_dict["openai_model"]
            if "openai_voice" in config_dict:
                self.openai_voice = config_dict["openai_voice"]
            if "openai_instructions" in config_dict:
                self.openai_instructions = config_dict["openai_instructions"]
            if "openai_speed" in config_dict:
                self.openai_speed = float(config_dict["openai_speed"])
            if "delay_per_char" in config_dict:
                self.delay_per_char = self._coerce_playback_delay(
                    config_dict["delay_per_char"], 0.01, 0.01
                )
            if "max_delay" in config_dict:
                self.max_delay = self._coerce_playback_delay(
                    config_dict["max_delay"], 0.5, 0.5
                )
            if "speaker_change_delay" in config_dict:
                self.speaker_change_delay = self._coerce_speaker_change_delay(
                    config_dict["speaker_change_delay"]
                )
            if "auto_translate" in config_dict:
                self.auto_translate = str(config_dict["auto_translate"]) == "True"
            if "profanity_enabled" in config_dict:
                self.profanity_enabled = str(config_dict["profanity_enabled"]) == "True"
                if self.profanity_enabled:
                    self._load_profanity_list()
            self._apply_translate_config(config_dict)
            if "tts_to_mic" in config_dict:
                self.tts_to_mic = str(config_dict["tts_to_mic"]) == "True"
            if "tts_mic_monitor" in config_dict:
                self.tts_mic_monitor = str(config_dict["tts_mic_monitor"]) == "True"
            logger.info("Engine configuration updated in real-time.")
        except Exception as e:
            logger.error(f"Failed to update config in real-time: {e}")

