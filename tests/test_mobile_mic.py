"""Mock tests for the Mobile Microphone module.

They cover ADB parsing, scrcpy argument building, settings migration,
dependency verification and the controller state machine with a simulated
phone. Real-device behaviour (USB cable, Wi-Fi, Android prompts, audio
routing through VB-CABLE) still needs manual testing on hardware.
"""

import configparser
import hashlib
import io
import logging
import os
import tempfile
import threading
import time
import unittest
import zipfile
from dataclasses import replace
from unittest import mock

from core.mobile_mic import adb as adb_mod
from core.mobile_mic import audio_devices, audio_routing, core_audio, vbcable
from core.mobile_mic.meter import AudioMeter, to_dbfs
from core.mobile_mic import camera as phone_camera
from core.mobile_mic import controller as ctl
from core.mobile_mic import dependencies as deps
from core.mobile_mic import scrcpy
from core.mobile_mic import screen_share as share
from core.mobile_mic import voice_alerts
from core.mobile_mic.follow import PhoneProcessFollower
from core.mobile_mic.adb import AdbDevice, MdnsService
from core.mobile_mic.process_utils import CommandResult
from core.mobile_mic.settings import DEFAULTS, SECTION, load_settings, migrate, store_settings

HELP_V3 = """
    --audio-bit-rate=value
    --audio-buffer=ms
    --audio-codec=name
        Select an audio codec (opus, aac, flac or raw).
    --audio-output-buffer=ms
    --audio-source=source
        Select the audio source. Possible values are:
         - "output": forwards the whole audio output
         - "mic": captures the microphone.
         - "mic-unprocessed": captures the microphone unprocessed
         - "mic-camcorder": ...
         - "mic-voice-recognition": ...
         - "mic-voice-communication": ...
    --no-control
    --no-video
    --no-window
    --require-audio
    -e, --select-tcpip
    -d, --select-usb
"""
HELP_V2 = """
    --audio-bit-rate=value
    --audio-buffer=ms
    --audio-codec=name
        Select an audio codec (opus, aac or raw).
    --audio-source=source
        Possible values are "output" and "mic".
    --no-control
    --no-video
"""
PHONE_IP_ADDR = """1: lo: <LOOPBACK,UP,LOWER_UP> mtu 65536 qdisc noqueue state UNKNOWN
    inet 127.0.0.1/8 scope host lo
       valid_lft forever preferred_lft forever
37: wlan0: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500 qdisc htb state UP
    inet 192.168.1.39/24 brd 192.168.1.255 scope global dynamic wlan0
       valid_lft 498806sec preferred_lft 498806sec
"""


class AdbParsingTests(unittest.TestCase):
    def test_parse_devices_usb_wireless_mdns_and_unauthorized(self):
        output = (
            "List of devices attached\n"
            "R58M123ABC             device usb:1-1 product:o1s model:SM_G991B device:o1s transport_id:2\n"
            "192.168.1.20:37123     device product:panther model:Pixel_7 device:panther transport_id:5\n"
            "adb-R58M123ABC-xYz12._adb-tls-connect._tcp device product:o1s model:SM_G991B transport_id:6\n"
            "XYZ987                 unauthorized usb:1-2 transport_id:7\n"
        )
        devices = adb_mod.parse_devices(output)
        self.assertEqual(devices[0].connection, "usb")
        self.assertEqual(devices[0].display_model, "SM G991B")
        self.assertEqual(devices[1].connection, "wireless")
        self.assertEqual(devices[2].connection, "wireless")
        self.assertEqual(devices[3].state, "unauthorized")
        self.assertFalse(devices[3].ready)

    def test_parse_mdns_services(self):
        output = (
            "List of discovered mdns services\n"
            "adb-R58M123ABC-xYz12\t_adb-tls-connect._tcp.\t192.168.1.20:41999\n"
            "adb-R58M123ABC-xYz12\t_adb-tls-pairing._tcp.\t192.168.1.20:38111\n"
        )
        services = adb_mod.parse_mdns_services(output)
        self.assertTrue(services[0].is_connect)
        self.assertEqual(services[0].address, "192.168.1.20:41999")
        self.assertEqual(services[0].device_serialno, "R58M123ABC")
        self.assertTrue(services[1].is_pairing)

    def test_pair_connect_and_error_classification(self):
        ok, guid = adb_mod.parse_pair_result("Successfully paired to 192.168.1.20:38111 [guid=adb-R58M-xYz]")
        self.assertEqual((ok, guid), (True, "adb-R58M-xYz"))
        self.assertTrue(adb_mod.parse_connect_result("already connected to 192.168.1.20:41999"))
        self.assertFalse(adb_mod.parse_connect_result("failed to connect to '192.168.1.20:5555': Connection refused"))
        self.assertEqual(adb_mod.classify_connect_error("failed to connect to x: Connection refused"), "Connection Refused")
        self.assertEqual(adb_mod.classify_connect_error("cannot connect to x: Connection timed out"), "Connection Timeout")
        self.assertEqual(adb_mod.classify_connect_error("cannot connect: Network is unreachable"), "Network Unreachable")

    def test_ip_detection_uses_real_phone_output(self):
        self.assertEqual(adb_mod.choose_device_ip(adb_mod.parse_ip_addresses(PHONE_IP_ADDR)), ("192.168.1.39", "wlan0"))

    def test_ip_detection_skips_cellular_and_accepts_other_wifi_names(self):
        addresses = [("rmnet_data0", "10.20.30.40"), ("swlan0", "192.168.43.1"), ("lo", "127.0.0.1")]
        self.assertEqual(adb_mod.choose_device_ip(addresses), ("192.168.43.1", "swlan0"))
        routes = adb_mod.parse_routes("192.168.0.0/24 dev eth0 proto kernel scope link src 192.168.0.7 \n")
        self.assertEqual(adb_mod.choose_device_ip([], routes), ("192.168.0.7", "eth0"))
        self.assertEqual(adb_mod.choose_device_ip([("rmnet0", "100.64.1.2")]), ("", ""))

    def test_detect_ip_falls_back_when_wlan0_missing(self):
        calls = []

        def runner(args, timeout=0, input_text=None):
            calls.append(args[1:])
            if args[-1] == "wlan0":
                return CommandResult(1, "", "Device \"wlan0\" does not exist.")
            if args[-1] == "show":
                return CommandResult(0, "4: wifi0: <UP>\n    inet 192.168.1.50/24 scope global wifi0\n", "")
            return CommandResult(0, "", "")

        client = adb_mod.AdbClient("adb", runner=runner)
        self.assertEqual(client.detect_ip("SER"), ("192.168.1.50", "wifi0"))
        self.assertIn(["-s", "SER", "shell", "ip", "-4", "route"], calls)

    def test_tcpip_and_usb_require_confirmation_text(self):
        def runner(args, timeout=0, input_text=None):
            if "tcpip" in args:
                return CommandResult(0, "restarting in TCP mode port: 5555\n", "")
            return CommandResult(0, "error: no devices/emulators found", "")

        client = adb_mod.AdbClient("adb", runner=runner)
        self.assertTrue(client.tcpip("SER", 5555)[0])
        self.assertFalse(client.usb("SER")[0], "exit code 0 alone is not success")

    def test_address_validation(self):
        self.assertTrue(adb_mod.valid_host("192.168.1.20"))
        self.assertFalse(adb_mod.valid_host("192.168.1.20; rm"))
        self.assertFalse(adb_mod.valid_port("70000"))
        self.assertEqual(adb_mod.format_address("fe80::1", 5555), "[fe80::1]:5555")


class ScrcpyTests(unittest.TestCase):
    def test_capabilities_from_v3_help(self):
        caps = scrcpy.parse_capabilities("scrcpy 3.1 <https://github.com/Genymobile/scrcpy>", HELP_V3)
        self.assertEqual(caps.version, (3, 1))
        self.assertTrue(caps.supports_audio)
        self.assertEqual(set(caps.audio_sources), {v for v, _ in scrcpy.AUDIO_SOURCES})
        self.assertEqual(set(caps.audio_codecs), {"raw", "flac", "opus", "aac"})

    def test_v2_hides_unsupported_options(self):
        caps = scrcpy.parse_capabilities("scrcpy 2.0", HELP_V2)
        self.assertEqual(caps.audio_sources, ("mic",))
        problems = scrcpy.validate_settings(scrcpy.AudioSettings(audio_source="mic-unprocessed", audio_codec="flac"), caps)
        self.assertEqual(len(problems), 2)
        args = scrcpy.build_command("scrcpy", scrcpy.AudioSettings(), caps)
        self.assertNotIn("--no-window", args)
        self.assertNotIn("--require-audio", args)

    def test_old_scrcpy_without_audio_is_rejected(self):
        caps = scrcpy.parse_capabilities("scrcpy 1.25", "--no-control\n")
        self.assertFalse(caps.supports_audio)
        self.assertTrue(scrcpy.validate_settings(scrcpy.AudioSettings(), caps))

    def test_build_command_modes_and_audio_options(self):
        caps = scrcpy.parse_capabilities("scrcpy 3.1", HELP_V3)
        base = scrcpy.AudioSettings()
        self.assertEqual(scrcpy.build_command("scrcpy", replace(base, connection_mode="usb"), caps)[1], "-d")
        for mode in ("usb_tcpip", "pairing", "manual"):
            self.assertEqual(scrcpy.build_command("scrcpy", replace(base, connection_mode=mode), caps)[1], "-e")
        args = scrcpy.build_command("scrcpy", base, caps, serial="R58M")
        self.assertEqual(args[1:3], ["-s", "R58M"])
        for flag in ("--no-video", "--no-control", "--audio-source=mic", "--audio-codec=raw",
                     "--audio-buffer=200", "--require-audio"):
            self.assertIn(flag, args)
        self.assertNotIn("--no-audio-playback", args)
        self.assertFalse(any(a.startswith("--audio-bit-rate") for a in args), "no bitrate for raw PCM")
        opus = scrcpy.build_command("scrcpy", replace(base, audio_codec="opus", audio_bitrate=96,
                                                      audio_output_buffer=20, require_audio=False), caps)
        self.assertIn("--audio-bit-rate=96K", opus)
        self.assertIn("--audio-output-buffer=20", opus)
        self.assertNotIn("--require-audio", opus)

    def test_clamping(self):
        self.assertEqual(scrcpy.clamp_buffer(5), 10)
        self.assertEqual(scrcpy.clamp_buffer(5000), 1000)
        self.assertEqual(scrcpy.clamp_buffer(204), 200)
        self.assertEqual(scrcpy.clamp_output_buffer(0), 1)
        self.assertEqual(scrcpy.clamp_bitrate(9999), 512)


class SettingsTests(unittest.TestCase):
    def test_defaults_match_spec(self):
        self.assertTrue(DEFAULTS.auto_connect)
        self.assertTrue(DEFAULTS.auto_reconnect)
        self.assertFalse(DEFAULTS.auto_start)
        self.assertEqual((DEFAULTS.audio_source, DEFAULTS.audio_codec, DEFAULTS.audio_buffer), ("mic", "raw", 200))
        self.assertEqual(DEFAULTS.tcpip_port, 5555)

    def test_round_trip(self):
        config = configparser.ConfigParser()
        self.assertEqual(load_settings(config), DEFAULTS)
        settings = replace(DEFAULTS, connection_mode="usb_tcpip", audio_buffer=350, tcpip_port=5556,
                           last_device_ip="10.0.0.5", last_connection_port="5556")
        store_settings(config, settings)
        self.assertEqual(load_settings(config), settings)
        self.assertEqual(config.get(SECTION, "config_version"), "2")

    def test_migration_from_first_version_keeps_user_choices(self):
        config = configparser.ConfigParser()
        config.read_string(
            "[mobile_microphone]\nconnection_mode = wireless\nauto_connect = False\naudio_buffer = 300\n"
            "last_serial = 192.168.1.20:41999\nlast_host = 192.168.1.20\nlast_port = 41999\n"
            "last_mdns_name = adb-R58M-xyz\npairing_code = 123456\n")
        settings = load_settings(config)
        self.assertEqual(settings.connection_mode, "pairing")
        self.assertFalse(settings.auto_connect, "a saved choice must survive the new default")
        self.assertEqual(settings.audio_buffer, 300)
        self.assertEqual(settings.last_device_serial, "192.168.1.20:41999")
        self.assertEqual(settings.last_device_ip, "192.168.1.20")
        self.assertEqual(settings.last_connection_port, "41999")
        self.assertFalse(config.has_option(SECTION, "pairing_code"))
        self.assertFalse(config.has_option(SECTION, "last_host"))

    def test_migration_without_mdns_becomes_manual(self):
        config = configparser.ConfigParser()
        config.read_string("[mobile_microphone]\nconnection_mode = wireless\nlast_host = 10.0.0.2\n")
        self.assertTrue(migrate(config))
        self.assertEqual(config.get(SECTION, "connection_mode"), "manual")
        self.assertFalse(migrate(config), "migration runs once")

    def test_secrets_and_privacy(self):
        config = configparser.ConfigParser()
        store_settings(config, replace(DEFAULTS, remember_ip=False, last_device_ip="10.0.0.5", last_device_serial="S1"))
        loaded = load_settings(config)
        self.assertEqual(loaded.last_device_ip, "")
        self.assertEqual(loaded.last_device_serial, "S1")
        store_settings(config, replace(DEFAULTS, remember_device=False, last_device_serial="S1", last_device_ip="1.2.3.4"))
        self.assertEqual(load_settings(config).last_device_serial, "")
        text = io.StringIO()
        config.write(text)
        self.assertNotIn("pairing", text.getvalue())

    def test_invalid_values_are_normalized(self):
        config = configparser.ConfigParser()
        config.read_string("[mobile_microphone]\naudio_codec = mp3\naudio_buffer = 9999\nconnection_mode = bluetooth\n"
                           "tcpip_port = 80\nconnection_timeout = 999\n")
        loaded = load_settings(config)
        self.assertEqual((loaded.audio_codec, loaded.audio_buffer, loaded.connection_mode), ("raw", 1000, "auto"))
        self.assertEqual((loaded.tcpip_port, loaded.connection_timeout), (5555, 60))


class DependencyTests(unittest.TestCase):
    RELEASE = {
        "tag_name": "v3.1",
        "assets": [{"name": "scrcpy-win64-v3.1.zip", "size": 10,
                    "browser_download_url": "https://github.com/Genymobile/scrcpy/releases/download/v3.1/scrcpy-win64-v3.1.zip",
                    "digest": "sha256:" + "a" * 64}],
    }

    def test_select_release_asset(self):
        self.assertEqual(deps.select_release_asset(self.RELEASE, suffix="win64").sha256, "a" * 64)
        release = {"tag_name": "v3.1", "assets": [
            dict(self.RELEASE["assets"][0], digest=None),
            {"name": "SHA256SUMS.txt", "browser_download_url": "https://github.com/Genymobile/scrcpy/releases/download/v3.1/SHA256SUMS.txt"},
        ]}
        sums = "b" * 64 + "  scrcpy-win64-v3.1.zip\n"
        self.assertEqual(deps.select_release_asset(release, suffix="win64", fetch_text=lambda _u: sums).sha256, "b" * 64)

    def test_rejects_untrusted_or_unverifiable_assets(self):
        bad = {"tag_name": "v3.1", "assets": [dict(self.RELEASE["assets"][0], browser_download_url="https://evil.example/x.zip")]}
        with self.assertRaises(deps.DependencyError):
            deps.select_release_asset(bad, suffix="win64")
        with self.assertRaises(deps.DependencyError):
            deps.select_release_asset({"tag_name": "v", "assets": [dict(self.RELEASE["assets"][0], digest=None)]}, suffix="win64")
        with self.assertRaises(deps.DependencyError):
            deps._check_host("http://github.com/x")

    def test_download_verifies_hash_and_extracts(self):
        payload = io.BytesIO()
        with zipfile.ZipFile(payload, "w") as archive:
            archive.writestr("scrcpy-win64-v3.1/scrcpy" + deps.EXE, b"binary")
        data = payload.getvalue()

        class Response(io.BytesIO):
            def geturl(self):
                return "https://objects.githubusercontent.com/file"

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        asset = deps.ReleaseAsset("v3.1", "scrcpy-win64-v3.1.zip", self.RELEASE["assets"][0]["browser_download_url"],
                                  len(data), hashlib.sha256(data).hexdigest())
        with tempfile.TemporaryDirectory() as app_dir:
            self.assertTrue(os.path.isfile(deps.download_scrcpy(asset, app_dir, opener=lambda *a, **k: Response(data))))
            with self.assertRaises(deps.DependencyError):
                deps.download_scrcpy(replace(asset, sha256="0" * 64), app_dir, opener=lambda *a, **k: Response(data))

    def test_safe_extract_blocks_path_traversal(self):
        with tempfile.TemporaryDirectory() as directory:
            archive_path = os.path.join(directory, "evil.zip")
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("../escape.txt", b"x")
            with self.assertRaises(deps.DependencyError):
                deps.safe_extract(archive_path, os.path.join(directory, "out"))

    @unittest.skipUnless(os.name == "nt", "Windows package layout")
    def test_verify_scrcpy_files(self):
        with tempfile.TemporaryDirectory() as folder:
            exe = os.path.join(folder, "scrcpy.exe")
            for name in ("scrcpy.exe", "SDL2.dll", "avcodec-61.dll", "avformat-61.dll", "avutil-59.dll", "swresample-5.dll"):
                open(os.path.join(folder, name), "wb").close()
            self.assertEqual(deps.verify_scrcpy_files(exe), (["scrcpy-server"], True))
            open(os.path.join(folder, "scrcpy-server"), "wb").close()
            self.assertEqual(deps.verify_scrcpy_files(exe), ([], True))
            os.remove(os.path.join(folder, "SDL2.dll"))
            open(os.path.join(folder, "SDL3.dll"), "wb").close()  # scrcpy 4+ layout
            self.assertEqual(deps.verify_scrcpy_files(exe), ([], True))


# ======================================================== controller mocks
class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds
        return False


class FakePhone:
    """A simulated Android phone + adb server."""

    def __init__(self, usb_serial="USB123", serialno="SERIALNO1", ip="192.168.1.39", usb=True, authorized=True):
        self.usb_serial = usb_serial
        self.serialno = serialno
        self.ip = ip
        self.usb_attached = usb
        self.authorized = authorized
        self.tcpip_port = None
        self.wireless_connected = set()
        self.extra_devices = []
        self.calls = []
        self.mdns = []
        self.refuse = False
        self.authorize_after_polls = None
        self._polls = 0

    def version(self):
        return "1.0.41"

    def start_server(self):
        self.calls.append(("start-server",))
        return CommandResult(0, "", "")

    def devices(self):
        self._polls += 1
        if self.authorize_after_polls is not None and self._polls >= self.authorize_after_polls:
            self.authorized = True
        result = []
        if self.usb_attached:
            result.append(AdbDevice(self.usb_serial, "device" if self.authorized else "unauthorized", model="CPH2781"))
        for address in sorted(self.wireless_connected):
            result.append(AdbDevice(address, "device", model="CPH2781"))
        return result + list(self.extra_devices)

    def mdns_services(self):
        return list(self.mdns)

    def connect(self, address, timeout=20):
        self.calls.append(("connect", address))
        host, port = adb_mod.split_address(address)
        if self.refuse or host != self.ip or port != self.tcpip_port:
            return False, f"failed to connect to '{address}': Connection refused"
        self.wireless_connected.add(address)
        return True, f"connected to {address}"

    def disconnect(self, address):
        self.calls.append(("disconnect", address))
        self.wireless_connected.discard(address)
        return True, ""

    def tcpip(self, serial, port):
        self.calls.append(("tcpip", serial, port))
        if serial != self.usb_serial or not self.authorized:
            return False, "error: device unauthorized"
        self.tcpip_port = port
        return True, f"restarting in TCP mode port: {port}"

    def usb(self, serial):
        self.calls.append(("usb", serial))
        self.tcpip_port = None
        self.wireless_connected.clear()
        return True, "restarting in USB mode"

    def detect_ip(self, serial):
        self.calls.append(("detect_ip", serial))
        return (self.ip, "wlan0") if self.ip else ("", "")

    def getprop(self, serial, name):
        return self.serialno if name == "ro.serialno" else ""

    def pair(self, address, code):
        self.calls.append(("pair", address))
        return True, "adb-SERIALNO1-abc", "Successfully paired"

    def open_settings(self, serial, screen):
        self.calls.append(("open_settings", serial, screen))
        return True, screen

    def device_details(self, serial):
        return {"name": "My Phone", "model": "CPH2781", "manufacturer": "OPPO", "serialno": self.serialno,
                "android": "16", "ip": self.ip}


class FakeProcess:
    _next_pid = 4_000_000_000

    def __init__(self):
        FakeProcess._next_pid += 1
        self.pid = FakeProcess._next_pid
        self.stdout = iter(())
        self.returncode = None
        self._done = threading.Event()

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        self._done.wait(timeout)
        return self.returncode

    def crash(self, code=1):
        self.returncode = code
        self._done.set()

    def terminate(self):
        self.crash(0)

    kill = terminate


class ControllerTestBase(unittest.TestCase):
    def make(self, phone=None, **settings):
        self.clock = FakeClock()
        self.phone = phone or FakePhone()
        self.processes = []
        self.saved = []

        def popen(args, **kwargs):
            self.assertFalse(kwargs.get("shell"))
            process = FakeProcess()
            process.args = args
            process.env = kwargs.get("env")
            self.processes.append(process)
            return process

        self.routes = []

        def router(pid, endpoint_id):
            self.routes.append((pid, endpoint_id))
            return audio_routing.RouteResult(self.route_ok, "test")

        self.route_ok = True
        controller = ctl.MobileMicController(
            "unused", replace(DEFAULTS, tcpip_warning_ack=True, **settings), logging.getLogger("test-mobile-mic"),
            on_settings_changed=self.saved.append, popen=popen, clock=self.clock, sleep=self.clock.sleep,
            router=router,
        )
        # Commands are driven synchronously: pretend the worker runs so the
        # public API only enqueues.
        controller._thread = type("AliveThread", (), {"is_alive": lambda self: True})()
        controller.adb = self.phone
        controller.capabilities = scrcpy.parse_capabilities("scrcpy 3.1", HELP_V3)
        controller._state.update(adb_path="adb.exe", scrcpy_path="scrcpy.exe",
                                 audio_sources=controller.capabilities.audio_sources,
                                 audio_codecs=controller.capabilities.audio_codecs)
        self.addCleanup(controller._kill_process)
        self.c = controller
        return controller

    def run_cmd(self, *command):
        self.c._handle(command)
        self.c._tick()
        return self.c.snapshot()

    def drain_exit(self):
        command = self.c._commands.get(timeout=2)
        self.assertEqual(command[0], "process_exited")
        self.c._handle(command)


class UsbFirstTests(ControllerTestBase):
    WIFI = "192.168.1.39:5555"

    def remembered_wifi(self, **extra):
        values = dict(connection_mode="usb_tcpip", last_connection="usb_tcpip", last_device_serial=self.WIFI,
                      last_device_ip="192.168.1.39", last_connection_port="5555", last_usb_serial="USB123",
                      last_serialno="SERIALNO1")
        values.update(extra)
        return values

    def test_usb_beats_wifi_after_usb_to_wifi(self):
        phone = FakePhone()
        phone.tcpip_port = 5555
        phone.wireless_connected.add(self.WIFI)  # the same phone on both transports
        self.make(phone, **self.remembered_wifi())
        self.c._selected_serial = self.WIFI
        self.assertTrue(self.c._try_reconnect())
        snap = self.c.snapshot()
        self.assertEqual(snap["device"]["serial"], "USB123")
        self.assertEqual(snap["connection_type"], "USB ADB")
        self.assertEqual(self.c.settings.connection_mode, "usb_tcpip", "Wi-Fi stays as the fallback")

    def test_wifi_is_the_fallback_without_usb(self):
        phone = FakePhone(usb=False)
        phone.tcpip_port = 5555
        self.make(phone, **self.remembered_wifi())
        self.assertTrue(self.c._try_reconnect())
        self.assertEqual(self.c.snapshot()["device"]["serial"], self.WIFI)
        self.assertIn(("connect", self.WIFI), phone.calls)

    def test_auto_mode_uses_usb_before_a_connected_wifi(self):
        phone = FakePhone()
        phone.tcpip_port = 5555
        phone.wireless_connected.add(self.WIFI)
        self.make(phone, **self.remembered_wifi(connection_mode="auto"))
        self.assertTrue(self.c._try_reconnect())
        self.assertEqual(self.c.snapshot()["device"]["serial"], "USB123")

    def test_usb_mode_never_uses_wifi(self):
        phone = FakePhone(usb=False)
        phone.tcpip_port = 5555
        phone.wireless_connected.add(self.WIFI)
        self.make(phone, **self.remembered_wifi(connection_mode="usb"))
        self.assertFalse(self.c._try_reconnect())
        self.assertFalse(any(call[0] == "connect" for call in phone.calls))

    def test_explicit_wireless_modes_keep_wifi(self):
        phone = FakePhone()
        phone.tcpip_port = 5555
        phone.wireless_connected.add(self.WIFI)
        self.make(phone, **self.remembered_wifi(connection_mode="manual", last_connection="manual"))
        self.c._selected_serial = self.WIFI
        self.assertTrue(self.c._try_reconnect())
        self.assertEqual(self.c.snapshot()["device"]["serial"], self.WIFI)

    def test_plugging_in_usb_switches_only_while_idle(self):
        phone = FakePhone(usb=False)
        phone.tcpip_port = 5555
        self.make(phone, **self.remembered_wifi())
        self.assertTrue(self.c._try_reconnect())
        self.assertEqual(self.c.snapshot()["device"]["serial"], self.WIFI)
        phone.usb_attached = True
        self.c._process = FakeProcess()  # microphone running: never interrupted
        self.c._watchdog()
        self.assertEqual(self.c.snapshot()["device"]["serial"], self.WIFI)
        self.c._process = None
        self.c._watchdog()
        self.assertEqual(self.c.snapshot()["device"]["serial"], "USB123")

    def test_a_different_usb_phone_does_not_replace_wifi(self):
        phone = FakePhone(usb=False)
        phone.tcpip_port = 5555
        self.make(phone, **self.remembered_wifi())
        self.assertTrue(self.c._try_reconnect())
        phone.extra_devices.append(AdbDevice("OTHERPHONE", "device", model="Pixel"))
        self.c._watchdog()
        self.assertEqual(self.c.snapshot()["device"]["serial"], self.WIFI)
        self.assertTrue(self.c._try_reconnect())
        self.assertEqual(self.c.snapshot()["device"]["serial"], self.WIFI, "another phone on USB is not ours")


class OneClickMicTests(ControllerTestBase):
    """Dashboard shortcuts: connect over USB / Wi-Fi, then start the mic."""

    def test_usb_connects_then_starts(self):
        self.make()
        snap = self.run_cmd("connect_usb_start")
        self.assertEqual(snap["state"], ctl.STARTING)
        self.assertEqual(self.processes[0].args[1:3], ["-s", "USB123"])

    def test_usb_without_phone_never_starts_audio(self):
        self.make(FakePhone(usb=False), last_device_ip="192.168.1.39", last_connection_port="5555")
        snap = self.run_cmd("connect_usb_start")
        self.assertEqual(self.processes, [])
        self.assertEqual(snap["state"], ctl.ERROR)

    def test_wifi_uses_the_remembered_phone_then_starts(self):
        phone = FakePhone(usb=False)
        phone.tcpip_port = 5555
        self.make(phone, connection_mode="usb_tcpip", last_device_ip="192.168.1.39", last_connection_port="5555")
        snap = self.run_cmd("connect_wireless_start", "", "")
        self.assertIn(("connect", "192.168.1.39:5555"), phone.calls)
        self.assertEqual(snap["state"], ctl.STARTING)
        self.assertEqual(self.processes[0].args[1:3], ["-s", "192.168.1.39:5555"])

    def test_public_api_enqueues_user_intent(self):
        self.make()
        self.c._cancel.set()
        self.c.connect_usb_and_start()
        self.assertFalse(self.c._cancel.is_set(), "a new click lifts an earlier Stop")
        self.assertEqual(self.c._commands.get_nowait(), ("connect_usb_start",))
        self.c.connect_wireless_and_start()
        self.assertEqual(self.c._commands.get_nowait(), ("connect_wireless_start", "", ""))


class UsbToWifiTests(ControllerTestBase):
    def test_one_click_usb_to_wifi_verifies_and_remembers(self):
        self.make()
        snap = self.run_cmd("usb_to_wifi")
        self.assertEqual(snap["state"], ctl.WIRELESS_CONNECTED)
        self.assertTrue(snap["can_unplug_usb"])
        self.assertIn(("tcpip", "USB123", 5555), self.phone.calls)
        self.assertIn(("connect", "192.168.1.39:5555"), self.phone.calls)
        self.assertEqual(snap["device"]["serial"], "192.168.1.39:5555")
        self.assertEqual(snap["tcpip_status"], "Enabled on port 5555")
        settings = self.c.settings
        self.assertEqual((settings.last_device_ip, settings.last_connection_port), ("192.168.1.39", "5555"))
        self.assertEqual(settings.connection_mode, "usb_tcpip")
        self.assertEqual(settings.last_serialno, "SERIALNO1")
        steps = [m for _s, _t, _l, m in self.c.logs_since(0) if "USB to Wi-Fi" in m]
        self.assertEqual(len(steps), len(ctl.USB_TO_WIFI_STEPS))

    def test_auto_start_after_usb_to_wifi(self):
        self.make(auto_start=True)
        snap = self.run_cmd("usb_to_wifi")
        self.assertEqual(snap["state"], ctl.STARTING)
        self.assertEqual(self.processes[0].args[1:3], ["-s", "192.168.1.39:5555"])

    def test_custom_port_and_disabled_auto_connect(self):
        self.make(tcpip_port=5600, auto_connect_after_tcpip=False)
        snap = self.run_cmd("enable_tcpip")
        self.assertIn(("tcpip", "USB123", 5600), self.phone.calls)
        self.assertFalse(any(call[0] == "connect" for call in self.phone.calls))
        self.assertEqual(snap["state"], ctl.USB_CONNECTED)
        self.assertIn("5600", snap["tcpip_status"])

    def test_no_usb_device(self):
        self.make(FakePhone(usb=False))
        snap = self.run_cmd("usb_to_wifi")
        self.assertEqual((snap["state"], snap["error_reason"]), (ctl.ERROR, ctl.NO_USB_DEVICE))

    def test_unauthorized_waits_then_continues(self):
        phone = FakePhone(authorized=False)
        phone.authorize_after_polls = 4
        self.make(phone)
        snap = self.run_cmd("usb_to_wifi")
        self.assertEqual(snap["state"], ctl.WIRELESS_CONNECTED)

    def test_unauthorized_times_out_without_bypassing(self):
        self.make(FakePhone(authorized=False))
        snap = self.run_cmd("usb_to_wifi")
        self.assertEqual(snap["error_reason"], ctl.AUTH_REQUIRED)
        self.assertFalse(any(call[0] == "tcpip" for call in self.phone.calls))

    def test_ip_not_found(self):
        self.make(FakePhone(ip=""))
        snap = self.run_cmd("usb_to_wifi")
        self.assertEqual(snap["error_reason"], ctl.IP_NOT_FOUND)
        self.assertFalse(any(call[0] == "tcpip" for call in self.phone.calls))

    def test_multiple_usb_devices_need_selection(self):
        phone = FakePhone()
        phone.extra_devices = [AdbDevice("OTHER9", "device")]
        self.make(phone)
        snap = self.run_cmd("usb_to_wifi")
        self.assertEqual(snap["error_reason"], ctl.MULTIPLE_DEVICES)
        self.c.select_device("USB123")
        self.assertEqual(self.run_cmd("usb_to_wifi")["state"], ctl.WIRELESS_CONNECTED)

    def test_connection_refused_is_reported(self):
        phone = FakePhone()
        phone.refuse = True
        self.make(phone)
        snap = self.run_cmd("usb_to_wifi")
        self.assertEqual(snap["error_reason"], "Connection Refused")

    def test_different_phone_on_ip_is_rejected(self):
        phone = FakePhone()
        phone.getprop = lambda serial, name: "SOMEONE_ELSE"
        self.make(phone)
        snap = self.run_cmd("usb_to_wifi")
        self.assertEqual(snap["error_reason"], ctl.DEVICE_MISMATCH)
        self.assertIn(("disconnect", "192.168.1.39:5555"), self.phone.calls)

    def test_cancel_stops_the_flow(self):
        self.make()
        original = self.phone.detect_ip

        def detect_and_cancel(serial):
            self.c.cancel_operation()
            return original(serial)

        self.phone.detect_ip = detect_and_cancel
        snap = self.run_cmd("usb_to_wifi")
        self.assertEqual(snap["message"], ctl.CANCELLED)
        self.assertNotEqual(snap["state"], ctl.ERROR)
        self.assertFalse(any(call[0] == "tcpip" for call in self.phone.calls))
        self.assertIsNone(snap["operation"])


class DisableTcpipTests(ControllerTestBase):
    def test_disable_stops_mic_switches_to_usb_and_verifies(self):
        self.make(auto_start=True)
        self.run_cmd("usb_to_wifi")
        self.assertEqual(len(self.processes), 1)
        snap = self.run_cmd("disable_tcpip")
        self.assertIsNotNone(self.processes[0].returncode, "scrcpy stopped first")
        self.assertIn(("usb", "192.168.1.39:5555"), self.phone.calls)
        self.assertEqual(snap["tcpip_status"], "Disabled")
        self.assertEqual(snap["state"], ctl.USB_CONNECTED)
        self.assertEqual(snap["device"]["serial"], "USB123")
        self.assertIsNone(self.c._reconnect_at)
        self.assertEqual(self.c.settings.connection_mode, "auto")

    def test_disable_without_transport_fails_clearly(self):
        self.make(FakePhone(usb=False))
        snap = self.run_cmd("disable_tcpip")
        self.assertEqual(snap["error_reason"], ctl.ADB_UNAVAILABLE)

    def test_disconnect_does_not_disable_tcpip(self):
        self.make()
        self.run_cmd("usb_to_wifi")
        snap = self.run_cmd("disconnect")
        self.assertEqual(snap["state"], ctl.DISCONNECTED)
        self.assertEqual(self.phone.tcpip_port, 5555, "phone still listens until Disable ADB TCP/IP")


class ConnectionTests(ControllerTestBase):
    def test_usb_start_reaches_streaming_with_explicit_serial(self):
        self.make(connection_mode="usb")
        snap = self.run_cmd("start_mic")
        self.assertEqual(snap["state"], ctl.STARTING)
        self.assertEqual(self.processes[0].args[1:3], ["-s", "USB123"])
        self.assertEqual(self.processes[0].env["ADB"], "adb.exe")
        self.clock.now += ctl.STREAMING_GRACE_S
        self.c._tick()
        snap = self.c.snapshot()
        self.assertEqual(snap["state"], ctl.STREAMING)
        self.assertEqual(snap["connection_type"], "USB ADB")

    def test_start_twice_and_start_stop_cycles(self):
        self.make()
        self.run_cmd("start_mic")
        self.run_cmd("start_mic")
        self.assertEqual(len(self.processes), 1)
        for _ in range(5):
            self.run_cmd("stop_mic")
            self.run_cmd("start_mic")
        self.assertEqual(len(self.processes), 6)
        self.assertEqual(sum(p.returncode is None for p in self.processes), 1)

    def test_manual_ip_connection(self):
        phone = FakePhone(usb=False)
        phone.tcpip_port = 5555
        self.make(phone, connection_mode="manual")
        snap = self.run_cmd("connect_wireless", "192.168.1.39", "5555")
        self.assertEqual(snap["state"], ctl.WIRELESS_CONNECTED)
        self.assertEqual(snap["connection_type"], "Wi-Fi (Manual IP)")

    def test_pairing_validates_and_never_logs_code(self):
        phone = FakePhone(usb=False)
        phone.tcpip_port = 41999
        self.make(phone, connection_mode="pairing")
        snap = self.run_cmd("pair", "192.168.1.39", "38111", "12ab", "")
        self.assertEqual(snap["error_reason"], "Invalid Pairing Code")
        snap = self.run_cmd("pair", "192.168.1.39", "38111", "123456", "38111")
        self.assertEqual(snap["error_reason"], "Invalid Address", "pairing and connection ports differ")
        snap = self.run_cmd("pair", "192.168.1.39", "38111", "123456", "41999")
        self.assertEqual(snap["state"], ctl.WIRELESS_CONNECTED)
        self.assertEqual(self.c.settings.last_mdns_name, "adb-SERIALNO1-abc")
        self.assertFalse(any("123456" in repr(s) for s in self.saved))
        self.assertFalse(any("123456" in entry[3] for entry in self.c.logs_since(0)))

    def test_pairing_mode_never_assumes_5555_and_uses_mdns(self):
        phone = FakePhone(usb=False)
        phone.tcpip_port = 42123
        phone.mdns = [MdnsService("adb-SERIALNO1-abc", "_adb-tls-connect._tcp", "192.168.1.39", 42123)]
        self.make(phone, connection_mode="pairing", last_mdns_name="adb-SERIALNO1-abc", last_device_ip="192.168.1.39")
        snap = self.run_cmd("connect_wireless", "", "")
        self.assertNotIn(("connect", "192.168.1.39:5555"), self.phone.calls)
        self.assertEqual(snap["device"]["serial"], "192.168.1.39:42123")

    def test_open_android_settings(self):
        self.make()
        self.run_cmd("open_settings", "wireless_debugging")
        self.assertIn(("open_settings", "USB123", "wireless_debugging"), self.phone.calls)

    def test_unsupported_codec_blocks_start(self):
        self.make()
        self.c.capabilities = scrcpy.parse_capabilities("scrcpy 2.0", HELP_V2)
        self.c.update_settings(replace(self.c.settings, audio_codec="flac"))
        snap = self.run_cmd("start_mic")
        self.assertEqual(self.processes, [])
        self.assertEqual(snap["state"], ctl.ERROR)


class ReconnectTests(ControllerTestBase):
    def test_backoff_schedule(self):
        self.assertEqual([ctl.backoff_delay(n) for n in range(1, 9)], [1, 2, 5, 10, 20, 30, 30, 30])

    def test_crash_reconnects_with_same_audio_settings(self):
        self.make(audio_codec="flac", audio_buffer=500, usb_audio_buffer=30)
        self.run_cmd("start_mic")
        self.assertIn("--audio-buffer=30", self.processes[0].args, "USB uses the USB buffer")
        self.processes[0].crash(1)
        self.drain_exit()
        self.assertEqual(self.c.snapshot()["state"], ctl.RECONNECTING)
        self.clock.now += ctl.backoff_delay(1)
        self.c._tick()
        self.assertEqual(len(self.processes), 2)
        self.assertIn("--audio-codec=flac", self.processes[1].args)
        self.assertIn("--audio-buffer=30", self.processes[1].args)
        self.assertEqual(self.c.snapshot()["reconnect_count"], 1)

    def test_stop_cancels_reconnect(self):
        self.make()
        self.run_cmd("start_mic")
        self.phone.usb_attached = False
        self.processes[0].crash(1)
        self.drain_exit()
        self.c.stop_mic()
        self.c._handle(self.c._commands.get_nowait())
        self.clock.now += 120
        self.c._tick()
        self.assertEqual(len(self.processes), 1)
        self.assertNotEqual(self.c.snapshot()["state"], ctl.RECONNECTING)

    def test_tcpip_off_after_phone_restart_requires_usb_setup(self):
        self.make()
        self.run_cmd("usb_to_wifi")
        self.phone.usb_attached = False
        self.phone.tcpip_port = None  # phone restarted: legacy TCP/IP is off
        self.phone.wireless_connected.clear()
        snap = self.run_cmd("reconnect")
        self.assertEqual(snap["state"], ctl.USB_SETUP_REQUIRED)
        self.assertEqual(sum(1 for c in self.phone.calls if c[0] == "tcpip"), 1, "never re-enabled without USB")

    def test_ip_change_is_recovered_by_usb_to_wifi(self):
        self.make()
        self.run_cmd("usb_to_wifi")
        self.phone.ip = "192.168.1.77"
        self.phone.wireless_connected.clear()
        self.phone.tcpip_port = None
        self.assertEqual(self.run_cmd("usb_to_wifi")["device"]["serial"], "192.168.1.77:5555")
        self.assertEqual(self.c.settings.last_device_ip, "192.168.1.77")

    def test_watchdog_detects_network_loss(self):
        self.make()
        self.run_cmd("usb_to_wifi")
        self.run_cmd("start_mic")
        self.phone.wireless_connected.clear()
        self.phone.usb_attached = False
        for _ in range(ctl.WATCHDOG_MISSES):
            self.clock.now += ctl.DEVICE_POLL_STREAMING_S
            self.c._tick()
        self.assertIn(self.c.snapshot()["state"], (ctl.RECONNECTING, ctl.USB_SETUP_REQUIRED))
        self.assertIsNotNone(self.processes[0].returncode)

    def test_wifi_comes_back_and_streams_again(self):
        self.make()
        self.run_cmd("usb_to_wifi")
        self.run_cmd("start_mic")
        self.phone.usb_attached = False
        self.processes[0].crash(1)
        self.phone.wireless_connected.clear()
        self.drain_exit()
        self.clock.now += ctl.backoff_delay(1)
        self.c._tick()  # tcpip still on -> reconnects to the same address
        self.assertEqual(len(self.processes), 2)
        self.assertEqual(self.processes[1].args[1:3], ["-s", "192.168.1.39:5555"])

    def test_startup_auto_detect_single_device(self):
        self.make()
        snap = self.run_cmd("auto_connect")
        self.assertEqual(snap["state"], ctl.USB_CONNECTED)
        self.assertEqual(self.processes, [], "Auto Start is off by default")

    def test_long_session_keeps_logs_bounded(self):
        self.make()
        for index in range(ctl.LOG_LIMIT * 3):
            self.c.log("info", f"line {index}")
        self.assertEqual(len(self.c.logs_since(0)), ctl.LOG_LIMIT)

    def test_threaded_worker_starts_and_shuts_down(self):
        self.make()
        self.c._cmd_detect = lambda: None
        self.c._thread = None
        self.c.start()
        self.c.start_mic()
        for _ in range(100):
            if self.processes:
                break
            threading.Event().wait(0.02)
        self.assertEqual(len(self.processes), 1)
        self.c.shutdown(timeout=2)
        self.assertFalse(self.c._thread.is_alive())
        self.assertIsNotNone(self.processes[0].returncode)


class AudioRoutingTests(ControllerTestBase):
    CABLE = "{0.0.0.00000000}.{185a00c0-3398-4892-b770-96289f352327}"

    def test_device_path_and_comparison(self):
        path = audio_routing.render_device_path(self.CABLE)
        self.assertEqual(path, "\\\\?\\SWD#MMDEVAPI#" + self.CABLE + "#{e6327cad-dcec-4949-ae8a-991e976a79d2}")
        self.assertTrue(audio_routing.same_endpoint(path.upper(), self.CABLE))
        self.assertFalse(audio_routing.same_endpoint("", self.CABLE))

    def test_route_reads_back_before_reporting_success(self):
        class Policy:
            stored = {}

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def set_output(self, pid, endpoint_id):
                self.stored[pid] = audio_routing.render_device_path(endpoint_id)

            def get_output(self, pid):
                return self.stored.get(pid, "")

        self.assertTrue(audio_routing.route_process_output(7, self.CABLE, policy_factory=Policy).ok)

        class Ignored(Policy):
            def set_output(self, pid, endpoint_id):
                pass

        result = audio_routing.route_process_output(8, self.CABLE, policy_factory=Ignored)
        self.assertFalse(result.ok, "no claim of success without Windows confirming it")

        class Reset(Policy):
            def set_output(self, pid, endpoint_id):
                self.stored[pid] = audio_routing.render_device_path(endpoint_id) if endpoint_id else ""

        Reset.stored = {10: audio_routing.render_device_path(self.CABLE)}
        self.assertTrue(audio_routing.route_process_output(10, "", policy_factory=Reset).ok,
                        "back to the Windows default is confirmed by an empty answer")
        Ignored.stored = {11: audio_routing.render_device_path(self.CABLE)}
        self.assertFalse(audio_routing.route_process_output(11, "", policy_factory=Ignored).ok)

        class Unavailable(Policy):
            def __enter__(self):
                raise audio_routing.AudioRoutingError("not offered")

        self.assertFalse(audio_routing.route_process_output(9, self.CABLE, policy_factory=Unavailable).ok)

    def test_controller_routes_only_the_running_scrcpy(self):
        self.make()
        snap = self.run_cmd("route_output", self.CABLE, "CABLE Input")
        self.assertEqual(self.routes, [], "nothing to route before Start")
        self.assertEqual(snap["output_route"], "Start the microphone first")
        self.run_cmd("start_mic")
        snap = self.run_cmd("route_output", self.CABLE, "CABLE Input")
        self.assertEqual(self.routes, [(self.processes[0].pid, self.CABLE)])
        self.assertEqual(snap["output_route"], "CABLE Input")
        self.route_ok = False
        snap = self.run_cmd("route_output", self.CABLE, "CABLE Input")
        self.assertIn("Volume Mixer", snap["output_route"])

    def test_endpoint_ids_and_cable_preference(self):
        endpoints = [
            audio_devices.AudioEndpoint("CABLE-A Input", "VB-Audio Cable A", "render", True, "{AAA}"),
            audio_devices.AudioEndpoint("CABLE Input", "VB-Audio Virtual Cable", "render", True, "{BBB}"),
            audio_devices.AudioEndpoint("CABLE Output", "VB-Audio Virtual Cable", "capture", True, "{CCC}"),
        ]
        output, capture = audio_devices.find_virtual_cable(endpoints)
        self.assertEqual(output.endpoint_id, "{0.0.0.00000000}.{bbb}")
        self.assertEqual(capture.endpoint_id, "{0.0.1.00000000}.{ccc}")


def _ep(name, flow, state=1, hw="VBAudioVACWDM"):
    prefix = "{0.0.0.00000000}." if flow == "render" else "{0.0.1.00000000}."
    return core_audio.Endpoint(prefix + "{" + name + "}", flow, state, name=name, friendly_name=name + " (VB-Audio)",
                               hardware_id=hw, devnode="ROOT\\MEDIA\\0001", sample_rate=48000, channels=2, bits=24)


class VbCableDetectionTests(unittest.TestCase):
    OK_NODE = core_audio.DevNodeStatus("ROOT\\MEDIA\\0001", True, status=0x180200B, provider="VB-Audio Software",
                                       version="3.5.2.0")

    def test_ready_uses_driver_identity_not_names(self):
        endpoints = [_ep("CABLE Input", "render"), _ep("CABLE In 16ch", "render", state=2),
                     _ep("CABLE Output", "capture"), _ep("Speakers", "render", hw="HDAUDIO")]
        status = vbcable.evaluate(endpoints, self.OK_NODE)
        self.assertEqual(status.state, vbcable.READY)
        self.assertEqual(status.playback.name, "CABLE Input")
        fake = [_ep("CABLE Input", "render", hw="SOMEONE_ELSE"), _ep("CABLE Output", "capture", hw="SOMEONE_ELSE")]
        self.assertEqual(vbcable.evaluate(fake, None).state, vbcable.NOT_INSTALLED, "names alone are not enough")

    def test_states(self):
        both = [_ep("CABLE Input", "render"), _ep("CABLE Output", "capture")]
        self.assertEqual(vbcable.evaluate([], None).state, vbcable.NOT_INSTALLED)
        self.assertEqual(vbcable.evaluate([], None, pending_reboot=True).state, vbcable.RESTART_REQUIRED)
        self.assertEqual(vbcable.evaluate([], None, service_present=True).state, vbcable.INSTALLED)
        restart = replace(self.OK_NODE, status=self.OK_NODE.status | core_audio.DN_NEED_RESTART)
        self.assertEqual(vbcable.evaluate(both, restart).state, vbcable.RESTART_REQUIRED)
        disabled = replace(self.OK_NODE, problem=core_audio.CM_PROB_DISABLED)
        self.assertEqual(vbcable.evaluate(both, disabled).state, vbcable.DEVICE_DISABLED)
        off = [_ep("CABLE Input", "render"), _ep("CABLE Output", "capture", state=core_audio.DEVICE_STATE_DISABLED)]
        self.assertEqual(vbcable.evaluate(off, self.OK_NODE).state, vbcable.DEVICE_DISABLED)

    def test_wave_format_and_devnode_parsing(self):
        blob = bytes.fromhex("fe ff 02 00 80 bb 00 00 00 65 04 00 06 00 18 00")
        self.assertEqual(core_audio.parse_wave_format(blob), (48000, 2, 24))
        self.assertEqual(core_audio.devnode_from_property("{1}.ROOT\\MEDIA\\0001"), "ROOT\\MEDIA\\0001")


class VbCableInstallTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.app_dir = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.app_dir, ignore_errors=True))
        self.setup = os.path.join(self.app_dir, "VBCABLE_Setup_x64.exe")
        open(self.setup, "wb").close()
        self.orig_find = vbcable.find_setup
        vbcable.find_setup = lambda _d: self.setup
        self.addCleanup(lambda: setattr(vbcable, "find_setup", self.orig_find))

    def install(self, states, signature=(True, "CN=BUREL VINCENT"), elevate=None):
        sequence = iter(states)

        def detector(pending_reboot=False):
            self.calls.append(("detect", pending_reboot))
            return vbcable.CableStatus(next(sequence))

        def run(path, args, cancel_event=None):
            self.calls.append(("elevate", path, args))
            return 0

        return vbcable.install(self.app_dir, detector=detector, signature_check=lambda _p: signature,
                               elevate=elevate or run)

    def test_already_installed_is_skipped(self):
        self.assertEqual(self.install([vbcable.READY]).state, vbcable.READY)
        self.assertFalse(any(c[0] == "elevate" for c in self.calls))

    def test_silent_install_then_restart_required(self):
        status = self.install([vbcable.NOT_INSTALLED, vbcable.INSTALLED])
        self.assertIn(("elevate", self.setup, "-i -h"), self.calls)
        self.assertEqual(status.state, vbcable.RESTART_REQUIRED)

    def test_ready_after_install(self):
        self.assertEqual(self.install([vbcable.NOT_INSTALLED, vbcable.READY]).state, vbcable.READY)

    def test_signature_check_ignores_powershell7_module_path(self):
        seen = {}

        def fake_run(args, **kwargs):
            seen.update(kwargs["env"])
            return CommandResult(0, "Valid|CN=BUREL VINCENT Entrepreneur individuel", "")

        original_run = vbcable.subprocess.run
        os.environ["PSModulePath"] = r"C:\Program Files\PowerShell\7\Modules"
        vbcable.subprocess.run = fake_run
        try:
            ok, _detail = vbcable.verify_signature(r"C:\x\VBCABLE_Setup_x64.exe")
        finally:
            vbcable.subprocess.run = original_run
            os.environ.pop("PSModulePath", None)
        self.assertTrue(ok)
        self.assertFalse([key for key in seen if key.upper() == "PSMODULEPATH"])
        self.assertEqual(seen["VB_SETUP"], r"C:\x\VBCABLE_Setup_x64.exe")

    def test_bad_signature_is_never_run(self):
        with self.assertRaises(vbcable.VbCableError):
            self.install([vbcable.NOT_INSTALLED], signature=(False, "NotSigned"))
        self.assertFalse(any(c[0] == "elevate" for c in self.calls))

    def test_declined_admin_and_failed_install(self):
        def declined(*_a, **_k):
            raise vbcable.VbCableError("Administrator permission was declined.", "Press Install VB-CABLE again")

        with self.assertRaises(vbcable.VbCableError) as caught:
            self.install([vbcable.NOT_INSTALLED], elevate=declined)
        self.assertTrue(caught.exception.fix)
        with self.assertRaises(vbcable.VbCableError):
            self.install([vbcable.NOT_INSTALLED, vbcable.NOT_INSTALLED])

    def test_download_rejects_wrong_hash(self):
        class Response(io.BytesIO):
            headers = {}

            def geturl(self):
                return vbcable.PACK_URL

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        with self.assertRaises(vbcable.VbCableError):
            vbcable.download_pack(self.app_dir, opener=lambda *a, **k: Response(b"not the pack"))


class MeterTests(unittest.TestCase):
    def test_meter_reads_peaks_and_stops(self):
        class Meter:
            def peak(self):
                return 0.5

            def close(self):
                pass

        class Audio:
            def open_meter(self, endpoint_id):
                return Meter()

            def close(self):
                pass

        meter = AudioMeter(audio_factory=Audio, interval=0.01)
        self.assertAlmostEqual(meter.measure("id", seconds=0.3), 0.5)
        meter.shutdown()
        self.assertEqual(round(to_dbfs(0.5)), -6)
        self.assertEqual(to_dbfs(0), -60.0)


class ReconnectLimitTests(ControllerTestBase):
    def test_gives_up_after_the_limit(self):
        self.make(reconnect_max_attempts=2)
        self.run_cmd("start_mic")
        self.phone.usb_attached = False
        self.processes[0].crash(1)
        self.drain_exit()
        for _ in range(5):
            self.clock.now += 60
            self.c._tick()
        snap = self.c.snapshot()
        self.assertEqual(snap["state"], ctl.ERROR)
        self.assertEqual(snap["error_reason"], ctl.RECONNECT_LIMIT)
        self.assertIsNone(self.c._reconnect_at)

    def tick(self, times=1, seconds=60):
        for _ in range(times):
            self.clock.now += seconds
            self.c._tick()

    def give_up(self, **settings):
        """App start without a phone: Wi-Fi refuses until the limit."""
        values = dict(connection_mode="auto", auto_start=True, reconnect_max_attempts=2, last_usb_serial="USB123",
                      last_serialno="SERIALNO1", last_device_serial="192.168.1.39:5555",
                      last_device_ip="192.168.1.39", last_connection_port="5555", last_connection="usb_tcpip")
        values.update(settings)
        self.make(FakePhone(usb=False), **values)
        self.run_cmd("auto_connect")
        self.tick(5)
        self.assertEqual(self.c.snapshot()["error_reason"], ctl.RECONNECT_LIMIT)

    def test_plugging_in_usb_after_the_limit_connects_and_starts(self):
        self.give_up()
        self.assertLessEqual(self.c._idle_timeout(), ctl.USB_WATCH_S)
        self.phone.usb_attached = True
        self.tick(seconds=ctl.USB_WATCH_S)
        self.assertEqual(self.c.snapshot()["device"]["serial"], "USB123")
        self.assertEqual(len(self.processes), 1)

    def test_allowing_usb_debugging_after_the_limit_connects(self):
        self.give_up()
        self.phone.authorized = False
        self.phone.usb_attached = True
        self.tick(seconds=ctl.USB_WATCH_S)
        self.assertEqual(self.processes, [])
        self.phone.authorized = True
        self.tick(seconds=ctl.USB_WATCH_S)
        self.assertEqual(len(self.processes), 1)

    def test_usb_after_the_limit_respects_stop_and_disconnect(self):
        self.give_up()
        self.run_cmd("stop_mic")
        self.phone.usb_attached = True
        self.tick(seconds=ctl.USB_WATCH_S)
        self.assertEqual(self.c.snapshot()["state"], ctl.USB_CONNECTED)
        self.assertEqual(self.processes, [], "the user stopped the microphone")

        self.give_up()
        self.run_cmd("disconnect")
        self.phone.usb_attached = True
        self.tick(3)
        self.assertEqual(self.c.snapshot()["state"], ctl.DISCONNECTED)

    def test_usb_watch_is_off_in_wireless_only_modes(self):
        self.give_up(connection_mode="manual", last_connection="manual")
        self.assertEqual(self.c._idle_timeout(), 30.0)
        self.phone.usb_attached = True
        self.tick(3)
        self.assertEqual(self.processes, [])

    def test_plugging_in_usb_does_not_wait_for_the_next_attempt(self):
        self.make(FakePhone(usb=False), connection_mode="auto", auto_start=True, last_usb_serial="USB123",
                  last_serialno="SERIALNO1")
        self.run_cmd("auto_connect")
        self.tick(6)
        self.assertGreater(self.c._reconnect_at - self.clock.now, 20)
        self.phone.usb_attached = True
        self.tick(seconds=ctl.USB_WATCH_S)
        self.assertEqual(len(self.processes), 1)

    def test_failing_audio_on_a_plugged_in_phone_still_hits_the_limit(self):
        self.make(reconnect_max_attempts=2, wifi_failover=False)
        self.run_cmd("start_mic")
        for _ in range(3):
            self.processes[-1].crash(1)
            self.drain_exit()
            self.tick()
        self.assertEqual(self.c.snapshot()["error_reason"], ctl.RECONNECT_LIMIT)
        count = len(self.processes)
        self.tick(5)
        self.assertEqual(len(self.processes), count, "no endless restarts")


CAMERA_LIST = """[server] INFO: List of cameras:
    --camera-id=0    (back, 4096x3072, fps={10, 15, 20, 24, 30}, zoom-range=[1, 10])
    --camera-id=1    (front, 2304x1728, fps={10, 15, 20, 30}, zoom-range=[1, 4])
"""


class PhoneCameraTests(unittest.TestCase):
    def test_parse_camera_list(self):
        cameras = phone_camera.parse_camera_list(CAMERA_LIST)
        self.assertEqual([c.camera_id for c in cameras], ["0", "1"])
        self.assertEqual(cameras[1].facing, "front")
        self.assertEqual(cameras[0].max_fps, 30)
        self.assertEqual(cameras[1].label, "#1 front 2304x1728, 30 fps")

    def test_command_uses_only_listed_options(self):
        args = phone_camera.build_camera_command("scrcpy.exe", phone_camera.CameraSettings(), serial="S1")
        self.assertEqual(args[:3], ["scrcpy.exe", "-s", "S1"])
        for needed in ("--video-source=camera", "--no-audio", "--no-control", "--camera-facing=front",
                       "--camera-ar=16:9", "--max-size=1920", "--camera-fps=30",
                       "--window-title=" + phone_camera.WINDOW_TITLE):
            self.assertIn(needed, args)
        by_id = phone_camera.build_camera_command("s", phone_camera.CameraSettings(camera_id="2", aspect="sensor"))
        self.assertIn("--camera-id=2", by_id)
        self.assertFalse(any(a.startswith(("--camera-facing", "--camera-ar")) for a in by_id))
        caps = scrcpy.parse_capabilities("scrcpy 2.0", "--video-source --no-audio --no-control --max-size --window-title")
        self.assertIn("camera-facing", phone_camera.missing_options(caps))

    def test_hints(self):
        self.assertEqual(phone_camera.hint_for_line("ERROR: Camera mirroring is not supported"),
                         "Camera mirroring needs Android 12 or newer.")
        self.assertIsNone(phone_camera.hint_for_line("INFO: Texture: 1920x1080"))

    def test_start_reports_running_and_stop(self):
        class Process:
            pid = 999999

            def __init__(self):
                self.code = None
                self.stdout = iter(["INFO: Renderer: direct3d11\n", "INFO: Texture: 1920x1080\n"])
                self.done = threading.Event()

            def poll(self):
                return self.code

            def wait(self, timeout=None):
                self.done.wait(timeout)
                return self.code

            def terminate(self):
                self.code = 1
                self.done.set()

            kill = terminate

        process = Process()
        logs = []
        cam = phone_camera.PhoneCamera(lambda level, message: logs.append(message), popen=lambda *a, **k: process)
        self.assertTrue(cam.start("scrcpy.exe", None, "S1", phone_camera.CameraSettings()))
        for _ in range(50):
            if cam.state == phone_camera.RUNNING:
                break
            time.sleep(0.01)
        self.assertEqual(cam.state, phone_camera.RUNNING)
        self.assertFalse(cam.start("scrcpy.exe", None, "S1", phone_camera.CameraSettings()), "only one process")
        cam.stop()
        for _ in range(50):
            if cam.state == phone_camera.STOPPED:
                break
            time.sleep(0.01)
        self.assertEqual(cam.state, phone_camera.STOPPED)
        self.assertFalse(cam.active)

    def test_settings_validation(self):
        bad = replace(DEFAULTS, camera_id="x", camera_facing="side", camera_max_size=999,
                      camera_aspect="1:1", camera_fps=120).normalized()
        self.assertEqual((bad.camera_id, bad.camera_facing, bad.camera_max_size, bad.camera_aspect, bad.camera_fps),
                         ("", "front", 1920, "16:9", 30))


class _ShareProcess:
    pid = 4242

    def __init__(self, lines=("INFO: Renderer: direct3d11\n", "INFO: Texture: 1080x2400\n")):
        self.code = None
        self.stdout = iter(lines)
        self.done = threading.Event()

    def poll(self):
        return self.code

    def wait(self, timeout=None):
        self.done.wait(timeout)
        return self.code

    def terminate(self):
        self.code = 1
        self.done.set()

    kill = terminate


def _wait_for(predicate, tries=200):
    for _ in range(tries):
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


class ScreenShareTests(unittest.TestCase):
    HELP = ("--max-size --max-fps --video-bit-rate --window-title --no-audio --audio-source --audio-dup "
            "--no-control --stay-awake --turn-screen-off")

    def test_default_command(self):
        args = share.build_share_command("scrcpy.exe", share.ScreenShareSettings(), serial="S1")
        self.assertEqual(args, ["scrcpy.exe", "-s", "S1", "--max-size=1920", "--max-fps=60", "--video-bit-rate=8M",
                                "--audio-source=output", "--stay-awake", "--window-title=" + share.WINDOW_TITLE])
        self.assertFalse(any("video-source" in a or "camera" in a for a in args), "display is scrcpy's default")

    def test_audio_and_control_variants(self):
        build = lambda **kw: share.build_share_command("s", share.ScreenShareSettings(**kw))
        self.assertIn("--no-audio", build(audio="off"))
        dup = build(audio="dup")
        self.assertIn("--audio-source=playback", dup)
        self.assertIn("--audio-dup", dup)
        self.assertNotIn("--audio-dup", build(audio="playback"))
        original = build(max_size=0)
        self.assertFalse(any(a.startswith("--max-size") for a in original))
        no_control = build(control=False, stay_awake=True, screen_off=True)
        self.assertIn("--no-control", no_control)
        self.assertNotIn("--stay-awake", no_control, "scrcpy refuses --stay-awake without control")
        self.assertNotIn("--turn-screen-off", no_control)
        self.assertIn("--turn-screen-off", build(screen_off=True))

    def test_picture_buffer(self):
        build = lambda **kw: share.build_share_command("s", share.ScreenShareSettings(**kw))
        self.assertFalse([a for a in build() if "video-buffer" in a], "no buffer unless chosen")
        self.assertIn("--video-buffer=80", build(video_buffer=80))
        caps = scrcpy.parse_capabilities("scrcpy 5.0.1", "    --max-fps=value\n")
        self.assertIn("video-buffer", share.missing_options(caps, share.ScreenShareSettings(video_buffer=80)))
        self.assertEqual((DEFAULTS.video_buffer(True), DEFAULTS.video_buffer(False)), (0, 0))
        config = configparser.ConfigParser()
        store_settings(config, replace(DEFAULTS, share_wifi_video_buffer=100, share_usb_video_buffer=20))
        loaded = load_settings(config)
        self.assertEqual((loaded.video_buffer(True), loaded.video_buffer(False)), (100, 20))
        bad = replace(DEFAULTS, share_wifi_video_buffer=9999, share_usb_video_buffer=-5).normalized()
        self.assertEqual((bad.video_buffer(True), bad.video_buffer(False)), (1000, 0))

    def test_every_option_is_checked_against_help(self):
        caps = scrcpy.parse_capabilities("scrcpy 5.0.1", self.HELP)
        for audio in ("output", "playback", "dup", "off"):
            for control in (True, False):
                settings = share.ScreenShareSettings(audio=audio, control=control, screen_off=True)
                self.assertEqual(share.missing_options(caps, settings), [])
                used = {a[2:].split("=")[0] for a in share.build_share_command("s", settings) if a.startswith("--")}
                self.assertTrue(used <= caps.options, used - caps.options)
        old = scrcpy.parse_capabilities("scrcpy 2.0", self.HELP.replace("--audio-dup ", ""))
        self.assertEqual(share.missing_options(old, share.ScreenShareSettings(audio="dup")), ["audio-dup"])

    def test_hints(self):
        self.assertEqual(share.hint_for_line("ERROR: Audio capture is not supported before Android 11"),
                         "The phone refused to share its sound (Android 11+ is needed). Try another sound option.")
        self.assertIsNone(share.hint_for_line("INFO: Texture: 1080x2400"))

    def test_start_runs_and_routes_selected_output(self):
        process = _ShareProcess()
        routes = []

        def router(pid, endpoint_id):
            routes.append((pid, endpoint_id))
            ok = len(routes) >= 2  # Windows refuses until scrcpy opens audio
            return audio_routing.RouteResult(ok, "confirmed" if ok else "E_INVALIDARG")

        logs = []
        screen = share.ScreenShare(lambda level, message: logs.append(message), router=router,
                                   sleep=lambda _s: None, popen=lambda *a, **k: process)
        settings = share.ScreenShareSettings(output_id="{0.0.0.00000000}.{speakers}")
        self.assertTrue(screen.start("scrcpy.exe", None, "S1", settings))
        self.assertTrue(_wait_for(lambda: screen.output_route == settings.output_id))
        self.assertEqual(screen.state, phone_camera.RUNNING)
        self.assertEqual(routes, [(4242, settings.output_id)] * 2)
        self.assertTrue(screen.route_output(""))
        self.assertEqual(routes[-1], (4242, ""))
        screen.stop()
        self.assertTrue(_wait_for(lambda: screen.state == phone_camera.STOPPED))
        self.assertTrue(any(m.startswith("Starting screen share:") for m in logs))

    def test_sound_only_command(self):
        settings = share.ScreenShareSettings(audio="dup", audio_buffer=80)
        args = share.build_sound_command("scrcpy.exe", settings, serial="S1")
        self.assertEqual(args, ["scrcpy.exe", "-s", "S1", "--no-video", "--no-control", "--audio-source=playback",
                                "--audio-dup", "--audio-buffer=80", "--require-audio",
                                "--window-title=" + share.SOUND_WINDOW_TITLE])
        caps = scrcpy.parse_capabilities("scrcpy 5.0.1", self.HELP)
        self.assertEqual(share.missing_sound_options(caps, settings), ["no-video", "audio-buffer", "require-audio"])

    def sound(self, process):
        now = [0.0]
        routes = []

        def router(pid, endpoint_id):
            routes.append(endpoint_id)
            return audio_routing.RouteResult(True, "ok")

        def sleep(seconds):
            now[0] += seconds
            time.sleep(0.001)

        sound = share.PhoneSound(lambda *_a: None, router=router, sleep=sleep, clock=lambda: now[0],
                                 popen=lambda *a, **k: process)
        return sound, routes

    def test_sound_runs_and_routes_without_a_video_line(self):
        sound, routes = self.sound(_ShareProcess())
        output = "{0.0.0.00000000}.{speakers}"
        self.assertTrue(sound.start("scrcpy.exe", None, "S1", share.ScreenShareSettings(output_id=output)))
        self.assertTrue(_wait_for(lambda: sound.output_route == output))
        self.assertEqual((sound.state, routes), (phone_camera.RUNNING, [output]))
        sound.stop()
        self.assertTrue(_wait_for(lambda: sound.state == phone_camera.STOPPED))

    def test_sound_buffers_separate_or_linked(self):
        own = replace(DEFAULTS, audio_buffer=200, usb_audio_buffer=20, share_wifi_buffer=80, share_usb_buffer=30)
        self.assertEqual((own.sound_buffer(True), own.sound_buffer(False)), (80, 30))
        linked = replace(own, share_same_buffer=True)
        self.assertEqual((linked.sound_buffer(True), linked.sound_buffer(False)), (200, 20))

    def test_upgrade_keeps_the_usb_buffer_for_phone_sound(self):
        config = configparser.ConfigParser()
        config.read_string("[mobile_microphone]\nconfig_version = 2\nusb_audio_buffer = 80\n")
        self.assertEqual(load_settings(config).sound_buffer(False), 80)

    def test_no_routing_without_sound(self):
        routes = []
        screen = share.ScreenShare(lambda *_a: None, router=lambda *a: routes.append(a),
                                   popen=lambda *a, **k: _ShareProcess())
        screen.start("scrcpy.exe", None, "S1", share.ScreenShareSettings(audio="off", output_id="{0.0.0.00000000}.{x}"))
        self.assertTrue(_wait_for(lambda: screen.state == phone_camera.RUNNING))
        time.sleep(0.05)
        self.assertEqual(routes, [])
        screen.stop()

    def test_missing_options_block_start(self):
        screen = share.ScreenShare(lambda *_a: None, popen=lambda *a, **k: self.fail("must not start"))
        caps = scrcpy.parse_capabilities("scrcpy 2.0", "--max-size --window-title")
        self.assertFalse(screen.start("scrcpy.exe", None, "S1", share.ScreenShareSettings(), caps))
        self.assertEqual(screen.state, phone_camera.FAILED)
        self.assertIn("--max-fps", screen.detail)

    def test_private_copy_skips_adb_and_updates(self):
        with tempfile.TemporaryDirectory() as root:
            source, target = os.path.join(root, "scrcpy"), os.path.join(root, "private")
            os.makedirs(source)
            for name in ("scrcpy.exe", "SDL3.dll", "scrcpy-server", "scrcpy.png", "adb.exe", "AdbWinApi.dll", "README.txt"):
                with open(os.path.join(source, name), "w") as handle:
                    handle.write(name)
            path = share.private_scrcpy(os.path.join(source, "scrcpy.exe"), target)
            self.assertEqual(path, os.path.join(target, "scrcpy.exe"))
            self.assertEqual(sorted(os.listdir(target)), ["SDL3.dll", "scrcpy-server", "scrcpy.exe", "scrcpy.png"])
            with open(os.path.join(source, "scrcpy-server"), "w") as handle:
                handle.write("new server version")
            share.private_scrcpy(os.path.join(source, "scrcpy.exe"), target)
            with open(os.path.join(target, "scrcpy-server")) as handle:
                self.assertEqual(handle.read(), "new server version")
            self.assertEqual(share.private_scrcpy(os.path.join(root, "missing.exe"), target),
                             os.path.join(root, "missing.exe"))

    def test_settings_validation(self):
        bad = replace(DEFAULTS, share_max_size=999, share_fps=7, share_bitrate=3, share_audio="loud",
                      share_output_id="not-an-endpoint").normalized()
        self.assertEqual((bad.share_max_size, bad.share_fps, bad.share_bitrate, bad.share_audio, bad.share_output_id),
                         (1920, 60, 8, "output", ""))
        self.assertEqual(replace(DEFAULTS, share_max_size=0).normalized().share_max_size, 0)


class FailoverTests(ControllerTestBase):
    WIFI = "192.168.1.39:5555"

    def setup_failover(self, usb=True, wifi=True, **extra):
        phone = FakePhone(usb=usb)
        if wifi:
            phone.tcpip_port = 5555
            phone.wireless_connected.add(self.WIFI)
        values = dict(connection_mode="usb_tcpip", wifi_failover=True, last_device_ip="192.168.1.39",
                      last_connection_port="5555", last_usb_serial="USB123", last_serialno="SERIALNO1",
                      audio_buffer=200)
        values.update(extra)
        self.make(phone, **values)
        self.alerts = []
        self.c.announce = self.alerts.append
        return phone

    def tick_failover(self):
        self.clock.now += ctl.FAILOVER_POLL_S
        self.c._tick()

    def test_usb_unplugged_moves_microphone_to_wifi_at_once(self):
        phone = self.setup_failover()
        self.run_cmd("start_mic")
        self.assertIn("-s", self.processes[0].args)
        self.assertEqual(self.processes[0].args[2], "USB123")
        self.assertIn("--audio-buffer=10", self.processes[0].args, "USB uses 10 ms")
        phone.usb_attached = False
        self.tick_failover()
        self.assertEqual(self.c.snapshot()["device"]["serial"], self.WIFI)
        self.assertEqual(len(self.processes), 2)
        self.assertEqual(self.processes[1].args[2], self.WIFI)
        self.assertIn("--audio-buffer=200", self.processes[1].args, "Wi-Fi keeps the normal buffer")
        self.assertIsNotNone(self.processes[0].returncode, "the USB scrcpy was stopped")
        self.assertIn("usb_lost_wifi", self.alerts)

    def test_usb_back_moves_microphone_to_usb_at_once(self):
        phone = self.setup_failover(usb=False)
        self.run_cmd("start_mic")
        self.assertEqual(self.processes[0].args[2], self.WIFI)
        phone.usb_attached = True
        self.tick_failover()
        self.assertEqual(self.c.snapshot()["device"]["serial"], "USB123")
        self.assertEqual(self.processes[-1].args[2], "USB123")
        self.assertIn("--audio-buffer=10", self.processes[-1].args)
        self.assertIn("usb_back", self.alerts)

    def test_scrcpy_exit_after_unplug_restarts_on_wifi_without_waiting(self):
        phone = self.setup_failover()
        self.run_cmd("start_mic")
        phone.usb_attached = False
        self.processes[0].crash(1)
        self.drain_exit()
        self.assertNotEqual(self.c.snapshot()["state"], ctl.RECONNECTING)
        self.assertEqual(self.processes[-1].args[2], self.WIFI)
        self.assertNotIn("mic_error", self.alerts)

    def test_standby_turns_tcpip_on_only_while_idle(self):
        phone = self.setup_failover(wifi=False, last_device_ip="", last_connection_port="")
        self.c._on_connected(phone.devices()[0])
        self.c._want_connected = True
        self.c._process = FakeProcess()  # microphone running
        self.tick_failover()
        self.assertFalse(any(call[0] == "tcpip" for call in phone.calls), "never cut a running stream")
        self.assertEqual(self.c.snapshot()["wifi_standby"], "Waiting (phone in use)")
        self.c._process = None
        self.clock.now += ctl.STANDBY_RETRY_S
        self.tick_failover()
        self.assertIn(("tcpip", "USB123", 5555), phone.calls)
        self.clock.now += ctl.TCPIP_SETTLE_S
        self.tick_failover()
        self.tick_failover()
        self.assertIn(("connect", self.WIFI), phone.calls)
        self.assertEqual(self.c.snapshot()["wifi_standby"], f"Ready ({self.WIFI})")
        self.assertIn("wifi_ready", self.alerts)
        self.assertEqual(self.c.snapshot()["device"]["serial"], "USB123", "still on USB")

    def test_screen_share_counts_as_busy(self):
        phone = self.setup_failover(wifi=False, last_device_ip="", last_connection_port="")
        self.c._on_connected(phone.devices()[0])
        self.c.extra_activity = lambda: True
        self.tick_failover()
        self.assertFalse(any(call[0] == "tcpip" for call in phone.calls))

    def test_without_wifi_backup_nothing_switches(self):
        phone = self.setup_failover(wifi_failover=False)
        self.run_cmd("start_mic")
        phone.usb_attached = False
        self.tick_failover()
        self.assertEqual(self.c.snapshot()["device"]["serial"], "USB123")
        self.assertEqual(len(self.processes), 1)

    def test_no_wifi_available_is_announced(self):
        phone = self.setup_failover(wifi=False)
        phone.refuse = True
        self.run_cmd("start_mic")
        phone.usb_attached = False
        self.tick_failover()
        self.assertIn("usb_lost_no_wifi", self.alerts)
        self.assertEqual(self.c.snapshot()["wifi_standby"], "Not available")

    def test_mic_events_are_announced(self):
        self.setup_failover()
        self.run_cmd("start_mic")
        self.clock.now += ctl.STREAMING_GRACE_S
        self.c._tick()
        self.run_cmd("stop_mic")
        self.assertIn("usb_connected", self.alerts)
        self.assertIn("mic_started", self.alerts)
        self.assertIn("mic_stopped", self.alerts)

    # ---- 3.12.3: the backup is ready before audio / video starts on USB
    def test_usb_start_prepares_wifi_before_audio_then_switches(self):
        for mode in ("usb_tcpip", "auto", "usb"):
            with self.subTest(mode=mode):
                phone = self.setup_failover(wifi=False, connection_mode=mode)  # phone was restarted
                launched_after = []
                real_launch = self.c._launch_scrcpy
                self.c._launch_scrcpy = lambda: (launched_after.append(list(phone.calls)), real_launch())
                self.run_cmd("connect_usb_start")
                self.assertIn(("tcpip", "USB123", 5555), launched_after[0], "TCP/IP comes before the audio")
                self.assertEqual(self.processes[0].args[2], "USB123", "audio still starts on USB")
                self.assertEqual(self.c.snapshot()["wifi_standby"], f"Ready ({self.WIFI})")
                phone.usb_attached = False
                self.processes[0].crash(2)
                self.drain_exit()
                self.assertEqual(self.processes[-1].args[2], self.WIFI)

    def test_ready_backup_does_not_restart_adbd(self):
        phone = self.setup_failover()
        self.run_cmd("connect_usb_start")
        self.assertFalse(any(call[0] == "tcpip" for call in phone.calls))

    def test_mic_start_never_cuts_a_running_screen_share(self):
        phone = self.setup_failover(wifi=False)
        self.c.extra_activity = lambda: True
        self.run_cmd("connect_usb_start")
        self.assertFalse(any(call[0] == "tcpip" for call in phone.calls))
        self.assertEqual(self.processes[0].args[2], "USB123", "the microphone still starts")

    def test_phone_without_wifi_still_starts_on_usb(self):
        phone = self.setup_failover(wifi=False, last_device_ip="", last_connection_port="")
        phone.ip = ""
        snap = self.run_cmd("connect_usb_start")
        self.assertEqual(snap["state"], ctl.STARTING)
        self.assertEqual(snap["wifi_standby"], "No Wi-Fi on the phone")
        self.assertFalse(snap["busy"])

    def test_usb_that_stays_away_after_tcpip_continues_on_wifi(self):
        phone = self.setup_failover(wifi=False)
        real = phone.tcpip

        def tcpip(serial, port):
            result = real(serial, port)
            phone.usb_attached = False
            return result

        phone.tcpip = tcpip
        self.run_cmd("connect_usb_start")
        self.assertEqual(self.processes[0].args[2], self.WIFI)

    def test_stop_while_preparing_starts_nothing(self):
        phone = self.setup_failover(wifi=False)
        real = phone.tcpip

        def tcpip(serial, port):
            self.c._cancel.set()
            return real(serial, port)

        phone.tcpip = tcpip
        snap = self.run_cmd("connect_usb_start")
        self.assertEqual(self.processes, [])
        self.assertFalse(snap["busy"])

    def test_reconnect_on_usb_prepares_wifi_again(self):
        phone = self.setup_failover(wifi=False)
        self.c._want_stream = True
        self.c._attempt_reconnect()
        self.assertIn(("tcpip", "USB123", 5555), phone.calls)
        self.assertEqual(self.processes[-1].args[2], "USB123")

    def test_auto_mode_keeps_trying_wifi_after_usb_is_lost(self):
        phone = self.setup_failover(wifi=False, connection_mode="auto", last_connection="usb")
        phone.usb_attached = False
        phone.tcpip_port = 5555
        self.assertTrue(self.c._try_reconnect())
        self.assertEqual(self.c.snapshot()["device"]["serial"], self.WIFI)

    def test_screen_share_prepares_wifi_first(self):
        phone = self.setup_failover(wifi=False)
        self.c._on_connected(phone.devices()[0])
        done = threading.Event()
        self.run_cmd("prepare_standby", done)
        self.assertTrue(done.is_set())
        self.assertIn(("connect", self.WIFI), phone.calls)
        self.assertEqual(self.c.snapshot()["state"], ctl.USB_CONNECTED, "the microphone state is untouched")
        self.assertEqual(self.processes, [])

    def test_screen_share_alone_notices_a_pulled_cable_fast(self):
        phone = self.setup_failover()
        self.c._on_connected(phone.devices()[0])
        self.c.extra_activity = lambda: True
        self.c._tick()
        self.assertLessEqual(self.c._idle_timeout(), ctl.FAILOVER_POLL_S)
        phone.usb_attached = False
        self.tick_failover()
        self.assertEqual(self.c.snapshot()["device"]["serial"], self.WIFI)
        self.assertEqual(self.processes, [], "the microphone was off and stays off")

    def test_lost_usb_without_wifi_is_announced_once(self):
        phone = self.setup_failover(wifi=False)
        phone.refuse = True
        self.c._on_connected(phone.devices()[0])
        phone.usb_attached = False
        for _ in range(4):
            self.tick_failover()
        self.assertEqual(self.alerts.count("usb_lost_no_wifi"), 1)

    def test_usb_buffer_applies_to_a_running_usb_microphone(self):
        self.setup_failover()
        self.run_cmd("start_mic")
        self.c.update_settings(replace(self.c.settings, usb_audio_buffer=80))
        self.assertTrue(self.c.apply_buffer(wireless=False))
        self.run_cmd(*self.c._commands.get_nowait())
        self.assertIn("--audio-buffer=80", self.processes[-1].args)
        self.assertEqual(len(self.processes), 2)

    def test_usb_buffer_leaves_a_wifi_microphone_alone(self):
        self.setup_failover(usb=False)
        self.run_cmd("start_mic")
        self.assertFalse(self.c.apply_buffer(wireless=False))
        self.assertTrue(self.c._commands.empty())

    def test_wifi_buffer_applies_to_a_running_wifi_microphone(self):
        self.setup_failover(usb=False)
        self.run_cmd("start_mic")
        self.c.update_settings(replace(self.c.settings, audio_buffer=80))
        self.assertTrue(self.c.apply_buffer(wireless=True))
        self.run_cmd(*self.c._commands.get_nowait())
        self.assertIn("--audio-buffer=80", self.processes[-1].args)
        self.assertEqual(len(self.processes), 2)

    def test_usb_buffer_menu_keeps_a_custom_value(self):
        keys = [c["key"] for c in scrcpy.usb_buffer_choices(70)]
        self.assertIn(70, keys)
        self.assertEqual(keys, sorted(set(keys)))

    def test_two_starts_at_once_open_one_window(self):
        opened = []

        def popen(args, **_kwargs):
            time.sleep(0.05)  # a slow process start widens the race
            opened.append(FakeProcess())
            return opened[-1]

        window = share.ScreenShare(lambda *_: None, popen=popen)
        self.addCleanup(lambda: [p.crash(0) for p in opened])
        threads = [threading.Thread(target=window.start, args=("scrcpy.exe", "", "USB123",
                                                               share.ScreenShareSettings())) for _ in range(3)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(5)
        self.assertEqual(len(opened), 1)


class VoiceAlertTests(unittest.TestCase):
    def make(self, language="th", enabled=True):
        self.dir = tempfile.mkdtemp()
        self.synth_calls, self.played = [], []
        self.now = [100.0]

        def synth(text, lang, path):
            self.synth_calls.append((text, lang))
            with open(path, "wb") as handle:
                handle.write(b"mp3")

        alerts = voice_alerts.VoiceAlerts(self.dir, enabled=lambda _key: enabled, language=lambda: language,
                                          synth=synth, play=lambda path, _stop: self.played.append(path),
                                          clock=lambda: self.now[0])
        return alerts

    def test_thai_phrase_cached_and_played(self):
        alerts = self.make()
        alerts.speak_now("usb_lost_wifi")
        alerts.speak_now("usb_lost_wifi")
        self.assertEqual(self.synth_calls, [("USB หลุด สลับไปใช้ Wi-Fi แล้ว", "th")], "generated once, then cached")
        self.assertEqual(len(self.played), 2)

    def test_all_clips_are_made_once_ahead_of_time(self):
        alerts = self.make()
        alerts._enabled = lambda key: not key.startswith("share_")
        alerts.speak_now("mic_started")
        wanted = [key for key in voice_alerts.PHRASES if not key.startswith("share_")]
        self.assertEqual(alerts.prepare_all(), len(wanted) - 1)
        self.assertEqual(alerts.prepare_all(), 0, "kept")
        for key in wanted:
            alerts.speak_now(key)
        self.assertEqual(len(self.synth_calls), len(wanted), "playing never makes a clip again")

    def test_making_clips_offline_stops_quietly(self):
        alerts, logs = self.make(), []
        alerts._synth = mock.Mock(side_effect=OSError("offline"))
        alerts._log = lambda level, message: logs.append(level)
        self.assertEqual((alerts.prepare_all(), alerts._synth.call_count, logs), (0, 1, ["info"]))

    def test_english_and_repeat_gap(self):
        alerts = self.make(language="en")
        self.assertEqual(alerts.text_for("usb_back"), "USB is back. Switched to USB")
        alerts._ensure_thread = lambda: None
        self.assertTrue(alerts.say("usb_back"))
        self.assertFalse(alerts.say("usb_back"), "no repeat within the gap")
        self.now[0] += voice_alerts.REPEAT_GAP_S + 0.1
        self.assertTrue(alerts.say("usb_back"))
        self.assertFalse(alerts.say("unknown_key"))

    def test_muted(self):
        alerts = self.make(enabled=False)
        self.assertFalse(alerts.say("mic_started"))

    def test_turned_off_while_waiting(self):
        alerts = self.make()
        on = [True]
        alerts._enabled = lambda _key: on[0]
        alerts._ensure_thread = lambda: None
        self.assertTrue(alerts.say("mic_started"))
        on[0] = False
        worker = threading.Thread(target=alerts._run)
        worker.start()
        self.assertTrue(_wait_for(alerts._queue.empty))
        alerts.shutdown()
        worker.join(5)
        self.assertEqual((alerts.spoken, self.played), ([], []))

    def test_worker_plays_queued_alert(self):
        alerts = self.make()
        alerts.say("mic_started")
        self.assertTrue(_wait_for(lambda: alerts.spoken == ["mic_started"]))
        alerts.shutdown()

    def test_system_tts_into_the_microphone(self):
        alerts = self.make()
        sent, closed, on = [], [], [False]

        class Clip:
            def done(self):
                return True

            def close(self):
                closed.append(True)

        alerts._to_mic = lambda _key: on[0]
        alerts._play_to_mic = lambda path: sent.append(path) or Clip()
        alerts.speak_now("mic_started")
        self.assertEqual((len(sent), len(self.played)), (0, 1), "off: speakers only")
        on[0] = True
        alerts.speak_now("share_started")
        self.assertEqual(sent, self.played[1:], "on: the microphone and the speakers")
        self.assertEqual(closed, [True])

    def test_missing_cable_still_plays_on_speakers(self):
        alerts = self.make()
        logs = []
        alerts._log = lambda level, message: logs.append(level)
        alerts._to_mic = lambda _key: True
        alerts._play_to_mic = mock.Mock(side_effect=RuntimeError("VB-CABLE is not installed"))
        alerts.speak_now("sound_started")
        self.assertEqual((len(self.played), logs), (1, ["warning"]))

    def test_every_phrase_has_both_languages(self):
        for key, (english, thai) in voice_alerts.PHRASES.items():
            self.assertTrue(english and thai, key)


class _FollowProcess:
    TITLE = "Screen Share"

    def __init__(self):
        self.state = phone_camera.STOPPED
        self.active = False
        self.serial = None
        self.exit_code = None
        self.starts = []
        self.stops = 0
        self.broken = False

    def start_on(self, serial):
        self.starts.append(serial)
        if self.broken:
            self.state, self.exit_code = phone_camera.FAILED, 1
            return False
        self.serial, self.active, self.state, self.exit_code = serial, True, phone_camera.RUNNING, None
        return True

    def stop(self):
        self.stops += 1
        self.active, self.state, self.exit_code = False, phone_camera.STOPPED, 1

    def drop(self, code):
        self.active, self.exit_code = False, code
        self.state = phone_camera.STOPPED if code == 0 else phone_camera.FAILED


class FollowerTests(unittest.TestCase):
    def make(self):
        self.proc = _FollowProcess()
        self.serial = ["USB123"]
        self.alerts = []
        self.now = [0.0]
        follower = PhoneProcessFollower(self.proc, lambda: self.serial[0], self.proc.start_on, self.alerts.append,
                                        ("share_started", "share_stopped", "share_error"), clock=lambda: self.now[0])
        return follower

    def settle(self, follower):
        self.now[0] += 4
        follower.poll()
        self.assertTrue(_wait_for(lambda: not follower._busy.locked()))
        follower.poll()

    def test_moves_to_the_new_transport(self):
        follower = self.make()
        follower.started()
        self.proc.start_on("USB123")
        follower.poll()
        self.serial[0] = "192.168.1.39:5555"
        self.settle(follower)
        self.assertEqual(self.proc.starts, ["USB123", "192.168.1.39:5555"])
        self.assertEqual(self.proc.stops, 1)
        self.assertIn("share_started", self.alerts)
        self.assertNotIn("share_stopped", self.alerts, "a move is not a stop")

    def test_restarts_after_the_cable_is_pulled(self):
        follower = self.make()
        follower.started()
        self.proc.start_on("USB123")
        follower.poll()
        self.proc.drop(2)  # scrcpy: device disconnected
        self.serial[0] = "192.168.1.39:5555"
        self.settle(follower)
        self.assertEqual(self.proc.starts[-1], "192.168.1.39:5555")

    def test_window_closed_by_user_stays_closed(self):
        follower = self.make()
        follower.started()
        self.proc.start_on("USB123")
        follower.poll()
        self.proc.drop(0)
        self.settle(follower)
        self.assertEqual(self.proc.starts, ["USB123"])
        self.assertFalse(follower.want)
        self.assertIn("share_stopped", self.alerts)

    def test_user_stop_is_announced_and_not_restarted(self):
        follower = self.make()
        follower.started()
        self.proc.start_on("USB123")
        follower.poll()
        follower.stopped()
        self.proc.stop()
        self.settle(follower)
        self.assertEqual(self.proc.starts, ["USB123"])
        self.assertIn("share_stopped", self.alerts)

    def test_changed_settings_restart_a_running_process_only(self):
        follower = self.make()
        follower.started()
        follower.restart("new buffer")
        self.assertEqual(self.proc.starts, [])
        self.proc.start_on("USB123")
        follower.restart("new buffer")
        self.settle(follower)
        self.assertEqual(self.proc.starts, ["USB123", "USB123"])
        self.assertTrue(follower.want)

    def test_gives_up_and_announces_error(self):
        follower = self.make()
        follower.started()
        self.proc.broken = True  # never comes up
        self.proc.state = phone_camera.FAILED
        for _ in range(follower_module_max() + 2):
            self.settle(follower)
        self.assertFalse(follower.want)
        self.assertIn("share_error", self.alerts)


def follower_module_max():
    from core.mobile_mic import follow
    return follow.MAX_RETRIES


if __name__ == "__main__":
    unittest.main()
