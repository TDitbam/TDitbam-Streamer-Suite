# Credits — TDitbam Streamer Suite

TDitbam Streamer Suite is developed and maintained by **Tditbam**.

## Development assistance

- **Gemini CLI** — earlier architecture, implementation, packaging, and documentation assistance.
- **OpenAI Codex** — Bot Live Chat session hardening, UI/localization updates, Windows integration, build automation, testing, and v3.6.0 packaging assistance.
- **Claude (Anthropic)** — on-demand administrator rights, module split, error-handling cleanup, and README/CHANGELOG restructuring.

AI tools assisted the development process; project direction, testing decisions, assets, and release ownership remain with Tditbam.

## Runtime libraries

| Project | Used for |
|---|---|
| [Qt 6](https://www.qt.io/) via [Qt for Python (PySide6)](https://doc.qt.io/qtforpython-6/) by The Qt Company | Desktop GUI (Qt Quick / QML, Direct3D 11 through Qt RHI), system tray — LGPLv3, dynamically linked, unmodified |
| [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter) | Previous desktop GUI, kept as a temporary rollback (`--legacy-ui`) |
| [TikTokLive](https://github.com/isaackogan/TikTokLive) | TikTok Live chat collection |
| [edge-tts](https://github.com/rany2/edge-tts) | Microsoft Edge online text-to-speech integration |
| [deep-translator](https://github.com/nidhaloff/deep-translator) | Optional chat translation |
| [pygame-ce](https://github.com/pygame-community/pygame-ce) | Audio mixer and playback |
| [psutil](https://github.com/giampaolo/psutil) | Process discovery, CPU usage, and affinity management |
| [pystray](https://github.com/moses-palmer/pystray) | Windows system tray integration and notifications |
| [Pillow](https://github.com/python-pillow/Pillow) | Icon and image loading |
| [gTTS](https://github.com/pndurette/gTTS) | Google text-to-speech provider and fallback |
| [pytchat](https://github.com/taizan-hokuto/pytchat) | YouTube Live chat collection |

These projects may include additional transitive dependencies. Their respective authors and contributors retain all rights under their own licenses.

## Mobile Microphone components

| Project | Used for | License |
|---|---|---|
| [VB-CABLE Virtual Audio Driver](https://vb-audio.com/Cable/) by VB-Audio Software | Virtual audio cable (CABLE Input → CABLE Output) | Donationware — VB-CABLE is a donationware, all participations are welcome |
| [scrcpy](https://github.com/Genymobile/scrcpy) by Genymobile / Romain Vimont | Audio-only capture of the Android microphone | Apache 2.0 |
| [Android Debug Bridge](https://developer.android.com/tools/adb) (AOSP, shipped inside the scrcpy release) | USB / Wi-Fi connection to the phone | Apache 2.0 |
| SDL3, FFmpeg, libusb (shipped inside the scrcpy release) | Audio playback, decoding, USB | zlib, LGPL 2.1+ |

These components are not owned by Tditbam and are included unmodified. Full notices are in `THIRD_PARTY_NOTICES.txt`.

## Clean microphone components

| Project | Used for | License |
|---|---|---|
| [Hush](https://huggingface.co/weya-ai/hush) by Weya AI | Noise filter model | Apache 2.0 |
| [DeepFilterNet 3](https://github.com/Rikorose/DeepFilterNet) by Hendrik Schröter | Noise filter model | MIT / Apache 2.0 |
| [RNNoise](https://github.com/xiph/rnnoise) by Jean-Marc Valin / Xiph.Org, packaged by [pyrnnoise](https://github.com/pengzhendong/pyrnnoise) | Noise filter | BSD 3-Clause, Apache 2.0 |
| [DeepFilterNet-rs](https://github.com/di-osc/DeepFilterNet-rs), based on [DeepFilterNet](https://github.com/Rikorose/DeepFilterNet) | Runs Hush and DeepFilterNet 3 | MIT |
| Python 3.12, NumPy, sounddevice / PortAudio, CFFI, pycparser | Separate process for the filter | PSF, BSD, MIT |

## Voice, AI, and streaming services

- **Microsoft Edge online speech service** — Edge voice synthesis through `edge-tts`.
- **Google Translate and Google Text-to-Speech** — translation and gTTS voice features.
- **YouTube Live, Twitch, and TikTok Live** — supported chat platforms.

The project is not affiliated with or endorsed by Microsoft, Google, OpenAI, YouTube, Twitch, or TikTok. Product names and trademarks belong to their respective owners.

## Build and distribution tools

- [Python](https://www.python.org/) and its standard library, including Tk/Tcl bindings (legacy UI).
- [PyInstaller](https://pyinstaller.org/) — Windows one-folder executable packaging.
- [Inno Setup](https://jrsoftware.org/isinfo.php) — Windows single-file installer packaging.
- [Git](https://git-scm.com/) and [GitHub](https://github.com/) — source control and project distribution.
- **GitHub REST API** — public repository tag checks for update availability.

## Project assets and platform integration

- The main `icon.ico`, application identity, configuration, and release direction are provided by **Tditbam**.
- Windows integration uses operating-system facilities including Task Scheduler, process affinity APIs, system tray behavior, and notifications.

For exact installed package versions, see `requirements.txt`, `requirements-build.txt`, and the generated build manifests.
