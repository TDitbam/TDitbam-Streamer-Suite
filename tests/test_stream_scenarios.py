"""Executable design examples. Do not change live chat or Windows settings."""
from collections import deque
from dataclasses import dataclass
import subprocess
import sys
import unittest

import psutil


@dataclass(frozen=True)
class Message:
    text: str
    expires: float
    generation: int


class ChatSimulation:
    """Single event timeline with a bounded queue of pending text."""
    def __init__(self, limit, ttl):
        if limit < 1 or ttl <= 0:
            raise ValueError("Positive limit and TTL required")
        self.limit, self.ttl = limit, ttl
        self.waiting = deque()
        self.generation = 0
        self.playing = None
        self.requests = []
        self.mic = deque()

    def receive(self, text, now):
        if len(self.waiting) == self.limit:
            self.waiting.popleft()
        self.waiting.append(Message(text, now + self.ttl, self.generation))

    def generate(self, now):
        while self.waiting:
            item = self.waiting.popleft()
            if now < item.expires:
                self.requests.append(item.text)
                return item
        return None

    def play_if_valid(self, clip, now):
        if clip.generation == self.generation and now < clip.expires:
            self.playing = clip

    def clear(self):
        self.generation += 1
        self.waiting.clear()
        self.playing = None


class ProfileSimulation:
    """Apply one foreground profile, tracking per-field ownership."""
    def __init__(self, settings):
        self.settings = settings
        self.owner = None
        self.saved = {}

    def activate(self, identity, values):
        if self.owner == identity:
            return
        if self.owner is not None:
            self.exit(self.owner)
        self.owner = identity
        for key, value in values.items():
            self.saved[key] = (self.settings[key], value)
            self.settings[key] = value

    def edit(self, key, value):
        self.saved.pop(key, None)
        self.settings[key] = value

    def exit(self, identity):
        if identity != self.owner:
            return
        for key, (original, applied) in self.saved.items():
            if self.settings[key] == applied:
                self.settings[key] = original
        self.saved.clear()
        self.owner = None


class QueueScenarios(unittest.TestCase):
    def test_overflow_then_expiry_before_provider_call(self):
        q = ChatSimulation(limit=2, ttl=5)
        q.receive("evicted", 0)
        q.receive("expired", 1)
        q.receive("fresh", 3)
        self.assertEqual([m.text for m in q.waiting], ["expired", "fresh"])
        self.assertEqual(q.generate(6).text, "fresh")
        self.assertEqual(q.requests, ["fresh"])

    def test_expiry_while_generating(self):
        q = ChatSimulation(3, 5)
        q.receive("slow", 0)
        q.play_if_valid(q.generate(1), 5)
        self.assertIsNone(q.playing)

    def test_clear_during_playback_rejects_late_audio_and_keeps_mic(self):
        q = ChatSimulation(3, 10)
        for text in ("playing", "in flight", "pending"):
            q.receive(text, 0)
        q.play_if_valid(q.generate(1), 2)
        self.assertEqual(q.playing.text, "playing")
        late = q.generate(2)
        q.mic.append("typed")
        q.clear()
        q.play_if_valid(late, 3)
        self.assertIsNone(q.playing)
        self.assertIsNone(q.generate(4))
        self.assertEqual(q.mic.popleft(), "typed")
        q.receive("new", 5)
        q.play_if_valid(q.generate(6), 7)
        self.assertEqual(q.playing.text, "new")


class ProfileScenarios(unittest.TestCase):
    def test_switch_reused_pid_stale_exit_and_user_override(self):
        state = dict(volume=80, chat=True)
        p = ProfileSimulation(state)
        p.activate((42, 1), dict(volume=20, chat=False))
        p.activate((42, 1), dict(volume=20, chat=False))
        p.activate((42, 2), dict(volume=30))
        p.exit((42, 1))
        self.assertEqual(state, dict(volume=30, chat=True))
        p.edit("volume", 40)
        p.edit("volume", 30)
        p.exit((42, 2))
        self.assertEqual(state["volume"], 30)

    def test_normal_and_forced_child_exit(self):
        for force in (False, True):
            with self.subTest(force=force):
                state = dict(volume=80, chat=True, delay=2)
                p = ProfileSimulation(state)
                # Use the interpreter directly so a Windows venv launcher
                # cannot outlive or obscure the simulated game process.
                python = getattr(sys, "_base_executable", sys.executable)
                with subprocess.Popen([python, "-c", "input()"], stdin=subprocess.PIPE) as child:
                    try:
                        identity = (child.pid, psutil.Process(child.pid).create_time())
                        p.activate(identity, dict(volume=20, chat=False, delay=0))
                        p.edit("volume", 45)
                        state["delay"] = 3
                        if force:
                            child.kill()
                        else:
                            child.stdin.write(b"done\n")
                            child.stdin.flush()
                        self.assertEqual(child.wait(timeout=10) != 0, force)
                        p.exit(identity)
                        p.exit(identity)
                        self.assertEqual(state, dict(volume=45, chat=True, delay=3))
                    finally:
                        if child.poll() is None:
                            child.kill()
