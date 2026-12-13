# 🎙️ TDitbam Streamer Suite

เครื่องมือ All-in-One สำหรับสตรีมเมอร์บน Windows รวมระบบอ่านแชทออกเสียง ตัวปรับแต่ง CPU และการใช้มือถือ Android เป็นไมโครโฟน กล้อง และจอที่สอง ไว้ในโปรแกรมเดียว

**เวอร์ชันล่าสุด:** ดูที่ [Releases](https://github.com/TDitbam/TDitbam-Streamer-Suite/releases) · **บันทึกการเปลี่ยนแปลง:** [CHANGELOG.md](./CHANGELOG.md)

---

## ✨ คุณสมบัติหลัก

### 🔊 Bot Live Chat
- อ่านแชทจาก **YouTube Live, Twitch และ TikTok Live** พร้อมกัน
- เลือกเสียงได้ 4 ระบบ

  | Provider | การตั้งค่าหลัก | สถานะ |
  |---|---|---|
  | Edge TTS | เสียง Premwadee/Niwat | พร้อมใช้งาน |
  | gTTS | ภาษาไทย/อังกฤษ | พร้อมใช้งาน |
  | Gemini API | Model, Voice, API key, Voice Style | ทดลอง |
  | OpenAI API | Model, Voice, API key, Style, Speed | ทดลอง |

- แปลแชทภาษาต่างประเทศเป็นไทย กรองคำหยาบ ข้ามอิโมจิ และอ่านชื่อเฉพาะตอนที่ผู้พูดเปลี่ยน
- แปลแชทแบบ**ออฟไลน์**ด้วยโมเดล AI ในเครื่องผ่าน [Ollama](https://ollama.com) (ไม่ต้องใช้อินเทอร์เน็ต ข้อความไม่ออกนอกเครื่อง) ดู [docs/offline-ai-th.md](./docs/offline-ai-th.md)
- ปรับเสียงและความหน่วงได้ทันทีโดยไม่ต้องรีสตาร์ท

> API key ที่กรอกในโปรแกรมจะถูกบันทึกใน `config.ini` แบบข้อความปกติ ถ้าไม่ต้องการ ให้ตั้งผ่าน environment variable `GEMINI_API_KEY` หรือ `OPENAI_API_KEY` แทน

### 📱 มือถือ Android
- **ไมโครโฟนมือถือ** ผ่าน scrcpy + ADB ไม่ต้องลงแอปบนมือถือ ใช้ USB ก่อนเสมอ และสลับไป Wi-Fi อัตโนมัติเมื่อสายหลุด
- **ติดตั้ง VB-CABLE** ได้ในตัว และส่งเสียงไปที่ CABLE Input ด้วยปุ่มเดียว
- **แชร์หน้าจอมือถือ** พร้อมเสียงมือถือเข้าคอม (Android 11+)
- **เว็บแคมจากมือถือ** สำหรับ OBS Virtual Camera (Android 12+)

### 🚀 Optimizer และเครื่องมือระบบ
- กำหนด **P-Core / E-Core** และ Process Priority ให้เกมและโปรแกรมที่เลือก มี preset เกมยอดนิยมกว่า 90 เกม
- **CPU Stability Engine** ตั้งเพดานความถี่ CPU ผ่าน Windows Power Plan ดูรายละเอียดที่ [docs/cpu-stability.md](./docs/cpu-stability.md)
- Dashboard แสดง CPU, RAM, GPU และโปรแกรมที่ใช้ทรัพยากรสูงสุด
- ล้างไฟล์ขยะ, WinGet Manager และตั้งเวลาปิดเครื่อง

### 🖥️ หน้าตาโปรแกรม
- UI แบบ Windows 11 Dark ด้วย **Qt Quick (QML) + PySide6** วาดผ่าน Direct3D 11 ถ้าการ์ดจอใช้ไม่ได้จะเปลี่ยนไปใช้ WARP หรือ Software renderer เอง
- ย่อและคืนหน้าต่างได้ทันทีโดยไม่สร้าง UI ใหม่ ระหว่างย่อหรือซ่อนลง Tray จะหยุดวาด UI แต่ Optimizer, อ่านแชท และไมโครโฟนมือถือยังทำงานตามปกติ

---

## 🔐 สิทธิ์ผู้ดูแลระบบ (Administrator)

โปรแกรมเปิดแบบผู้ใช้ทั่วไป และ**ขอสิทธิ์ admin เฉพาะตอนใช้ฟีเจอร์ที่ต้องใช้** ด้วยการเปิดโปรแกรมใหม่ผ่านหน้าต่าง UAC ของ Windows

| ไม่ต้องใช้ admin | ต้องใช้ admin |
|---|---|
| Bot Live Chat, ไมโครโฟน/กล้อง/จอมือถือ, Dashboard, WinGet, ตั้งเวลาปิดเครื่อง | Optimizer, CPU Stability, เปิดพร้อม Windows, ล้าง `C:\Windows\Temp` |

โปรแกรมจะขอสิทธิ์ตั้งแต่ตอนเปิด ถ้าเปิดตัวเลือกใดตัวเลือกหนึ่งต่อไปนี้ไว้:

- **App Settings → เปิดด้วยสิทธิ์ผู้ดูแลระบบเสมอ**
- **Auto Start Optimizer**
- **CPU Stability → Auto Apply on Startup**

ถ้ากดไม่อนุญาตในหน้าต่าง UAC โปรแกรมจะทำงานต่อแบบผู้ใช้ทั่วไป ส่วนการติดตั้ง VB-CABLE จะขอสิทธิ์ของตัวเองแยกต่างหาก

---

## 🛠️ การติดตั้ง

### ผู้ใช้ทั่วไป
1. ดาวน์โหลด `TDitbam-Streamer-Suite-Setup-vX.Y.Z.exe` จากหน้า [Releases](https://github.com/TDitbam/TDitbam-Streamer-Suite/releases)
2. ตรวจไฟล์ด้วย SHA-256 ที่แนบมา (ไม่บังคับ)
3. รันตัวติดตั้งแล้วทำตามขั้นตอน

### นักพัฒนา
ใช้ Python ใน `.venv` ของโปรเจกต์บน Windows (โค้ด UI ใหม่เขียนให้รันได้ตั้งแต่ Python 3.9)

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

ตัวเลือกตอนรัน:

- `--legacy-ui` หรือตัวแปร `STREAMER_SUITE_UI=legacy` ใช้ UI เดิม (CustomTkinter) ชั่วคราว
- `--graphics=d3d11|warp|software|opengl|vulkan` หรือตัวแปร `STREAMER_SUITE_GRAPHICS` เลือก graphics backend (ค่าเริ่มต้น `auto` = Direct3D 11 → WARP → Software)
- ถ้า graphics เริ่มไม่ได้ ครั้งถัดไปจะใช้ Software renderer เอง ลบ `%APPDATA%\TDitbam-Streamer-Suite\graphics_fallback.txt` เพื่อลอง Direct3D 11 อีกครั้ง
- วัดความเร็ว UI (เปิดโปรแกรม, ย่อ/คืนหน้าต่าง, CPU/RAM/GPU): `.\.venv\Scripts\python.exe tools\bench_gui.py --ui qml --cycles 100`

รันเทสต์:

```bash
pip install pytest
python -m pytest tests
```

### สร้าง EXE และตัวติดตั้ง

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
powershell -ExecutionPolicy Bypass -File .\build_release.ps1
```

สคริปต์ขอสิทธิ์ admin เอง แล้วสร้างไฟล์เหล่านี้:

- โปรแกรม: `dist\StreamerSuite\StreamerSuite.exe` + `dist\StreamerSuite\parts\`
- ตัวติดตั้ง: `installer\TDitbam-Streamer-Suite-Setup-v<เวอร์ชัน>.exe`
- Checksum: `installer\TDitbam-Streamer-Suite-Setup-v<เวอร์ชัน>-SHA256.txt`

ไฟล์ในโฟลเดอร์ `installer/` ไม่ต้อง commit ให้อัปโหลดขึ้นหน้า GitHub Releases แทน

---

## 📖 วิธีใช้งานเบื้องต้น
1. **Bot Live Chat:** ใส่ Video ID / ชื่อช่อง / Username ของแพลตฟอร์มที่ต้องการ แล้วกด Start
2. **เสียง:** เลือก Voice Provider และความหน่วงในหน้าตั้งค่าเสียง
3. **Optimizer:** เพิ่มชื่อไฟล์เกม (เช่น `valorant.exe`) แล้วกด **START OPTIMIZER** ที่ Dashboard
4. **ไมโครโฟนมือถือ:** เสียบสาย USB เปิด USB debugging บนมือถือ แล้วกดเชื่อมต่อในหน้าไมโครโฟนมือถือ

ค่าตั้งค่าและ log เก็บอยู่ที่ `%APPDATA%\TDitbam-Streamer-Suite\`

---

## 📁 โครงสร้างโปรเจกต์

| ที่อยู่ | หน้าที่ |
|---|---|
| `main.py` | จุดเริ่มโปรแกรม: กันเปิดซ้ำ และขอสิทธิ์ admin เมื่อจำเป็น |
| `core/` | TTS engine, logger, ตัวเช็กอัปเดต, การขอสิทธิ์ (`elevation.py`) |
| `core/collectors/` | ตัวอ่านแชท YouTube, Twitch, TikTok |
| `core/mobile_mic/` | ADB, scrcpy, VB-CABLE และตัวควบคุมไมโครโฟนมือถือ (`controller*.py`) |
| `gui/qt/` | UI หลัก: Python backend (`backend.py`, `controllers/`) + หน้าจอ QML (`qml/`) |
| `gui/` | UI เดิม CustomTkinter (`*_frame.py`, `logic*.py`) สำรองไว้ใช้ด้วย `--legacy-ui` และคำแปล `i18n.py` |
| `optimizer/` | การจัดการ CPU, CPU Stability, preset เกม และตัวล้างไฟล์ขยะ |
| `tests/` | ชุดทดสอบ (pytest / unittest) |
| `docs/` | เอกสารเชิงลึก |
| `build_exe.spec`, `build_release.ps1`, `installer_script.iss` | สร้าง EXE และตัวติดตั้ง |

---

## 🤝 เครดิต
- **Developer & Release Owner:** TDitbam
- **AI Development Assistance:** Gemini CLI, OpenAI Codex และ Claude
- **Runtime:** Qt 6 / PySide6 (LGPLv3), CustomTkinter (UI สำรอง), TikTokLive, edge-tts, deep-translator, pygame-ce, psutil, pystray, Pillow, gTTS, pytchat
- **ซอฟต์แวร์ที่รวมมาในตัวติดตั้ง:** scrcpy, ADB, VB-CABLE ดู [THIRD_PARTY_NOTICES.txt](./THIRD_PARTY_NOTICES.txt)

รายชื่อเต็มอยู่ที่ [CREDITS.md](./CREDITS.md)

---
*Released under MIT License — 2026 TDitbam*
