# 🎙️ TDitbam Streamer Suite (v3.6.14)

## v3.6.14 — Automatic Live Trim collection

- Adaptive Stability จะพยายามเก็บ frametime จาก PresentMon โดยอัตโนมัติเมื่อมีเกมที่รองรับอยู่ด้านหน้า โดยไม่สร้างไฟล์ telemetry บน SSD
- รวมค่าเซนเซอร์จาก HWiNFO Shared Memory หากเปิดใช้งานไว้ และแสดงสถานะชัดเจนเมื่อไม่พบ PresentMon/เกม

## v3.6.13 — EasyDonate

ปุ่มโดเนทเปิดหน้า EasyDonate ของ TDitbam ในเบราว์เซอร์

Adaptive Stability สามารถเริ่ม PresentMon ที่ติดตั้งอยู่บนเครื่องเพื่อเก็บ frametime ในหน่วยความจำ และรวมกับสถานะ CPU จาก HWiNFO เมื่อเลือก Adaptive Stability แล้วกด Apply โดยเว้นช่อง JSON ไว้ ระบบจะไม่สร้างไฟล์ telemetry ลง SSD หากไม่พบเกมหรือ PresentMon จะแสดงสถานะพักและไม่ปรับเพดาน

## v3.6.12 — คืนค่า Windows ทั้งเครื่อง

ที่ **Optimizer → CPU Stability** กด **Restore Windows defaults** เพื่อคืนเพดานความถี่, Minimum/Maximum Processor State และ EPP ตามค่า AC ก่อนแอปปรับในทุก Power Plan ที่มีข้อมูลสำรอง ระบบอ่านค่ากลับจาก Windows ก่อนลบรายการสำรองของแต่ละแผน หากคืนบางแผนไม่ได้จะเก็บรายการนั้นไว้ให้ลองอีกครั้ง

ปุ่มนี้หยุด Live Trim ปิด Auto Apply on Startup และพักการกำหนดคอร์และ Priority ของ Optimizer ทุกเกม เมื่อมีค่าเดิมจากเซสชันนี้ แอปจะคืนค่าที่แอปยังเป็นผู้กำหนดอยู่ สำหรับเกมที่เปิดค้างมาจากรุ่นเก่า ให้เปิดเกมใหม่เพื่อรับค่าเริ่มต้นจาก Windows อีกครั้ง เปิด **Apply game core and priority rules** เมื่อต้องการใช้กฎเกมที่บันทึกไว้อีกครั้ง

## v3.6.11 — กฎคอร์รายเกมและเซนเซอร์ HWiNFO

เลือก **Use game core rule** เพื่อให้เกมยึดกฎ P-Core หรือ E-Core ของตัวเองเมื่อเปิด CPU Stability ได้ Log แสดงกฎ แหล่งที่เลือกคอร์ และ mask ที่ใช้ หน้า CPU Stability รองรับ HWiNFO Shared Memory แบบอ่านอย่างเดียว

## v3.6.10 — อ่านเซนเซอร์แยกจาก Live Trim

หน้า CPU Stability แสดงค่าจาก LibreHardwareMonitor บนเครื่องหรือไฟล์ JSON แบบอ่านอย่างเดียวได้โดยไม่ต้องเปิด Live Trim

## v3.6.9 — ลดการเขียน Log ลงดิสก์

บันทึกบนหน้าจอยังแสดงทันที ส่วนไฟล์ log จะเขียนเป็นชุดทุก 60 วินาทีเฉพาะเมื่อมีรายการค้าง และจะบันทึกรายการที่เหลือเมื่อปิดโปรแกรมตามปกติ

## อัปเดตล่าสุด — 30 กันยายน 2026

- Bot Live Chat อ่านชื่อผู้ใช้เฉพาะเมื่อผู้พูดเปลี่ยน คนเดิมที่ส่งข้อความต่อเนื่องจะไม่ถูกอ่านชื่อซ้ำ
- เพิ่มค่าหน่วงเมื่อเปลี่ยนผู้พูด ปรับได้แบบเรียลไทม์ตั้งแต่ 0–10 วินาที (ค่าเริ่มต้น 0.75 วินาที)
- ข้าม shortcode อิโมจิรูปแบบ `:อิโมจิ:` ก่อนส่งข้อความเข้า TTS และไม่สร้างเสียงหากไม่มีข้อความเหลือ

- ปรับ GUI ทั้งโปรแกรมด้วย design system กลาง: สี ระยะห่าง card ปุ่ม input และ typography เป็นชุดเดียวกัน
- ปรับ Sidebar ใหม่พร้อมสถานะหน้าที่เลือก และจัดทุกหน้าให้ responsive ตั้งแต่ขนาดหน้าต่าง 1000×700
- จัด workflow ของ Bot Live Chat, Optimizer, Cleanup, Windows Tools และ Settings ใหม่ให้ลำดับใช้งานชัดและลดความรก
- แก้ white flash ตอนเปิด/restore: ซ่อน native window จน dark first frame วาดเสร็จ และสร้างหน้ารองเมื่อเปิดใช้งานครั้งแรก
- เปิดหน้าต่างกลับจาก taskbar/System Tray โดยใช้ UI เดิม ไม่ซ่อนและบังคับวาด widget ทั้งหมดใหม่ทุกครั้ง
- ลด startup GUI จากประมาณ 893ms เหลือ 188–245ms ใน regression test พร้อม atomic Dashboard refresh ที่ไม่ลบกล่องจนว่าง
- Quick Add ไม่ redraw หรือ reset โปรแกรมที่เลือกเมื่อรายการโปรเซสจากรอบ refresh ไม่มีการเปลี่ยนแปลง
- เพิ่มระบบ **Single Instance** ป้องกันการเปิดโปรแกรมซ้ำ โดยตรวจสอบก่อนโหลด GUI, ระบบเสียง และ log handlers
- เพิ่ม **Auto Start Optimizer** ใน App Settings ให้ Optimizer เริ่มทำงานเองหลังเปิดโปรแกรม
- Optimizer ปรับ affinity/priority เฉพาะรายการที่ผู้ใช้กำหนด และไม่แตะ Explorer, DWM หรือโปรเซส Windows อื่นโดยอัตโนมัติ
- `optimizer_config.ini` เก็บเฉพาะ Settings, Custom Programs และ Managed Directories ของเครื่องผู้ใช้ โดยสร้างโปรไฟล์พร้อมใช้ให้อัตโนมัติเมื่อไฟล์หาย
- รายชื่อเกมอ่านจาก `optimizer-config.ini` บน GitHub และมี `popular-games-cache.json` เป็นรายการล่าสุดที่ตรวจสอบผ่านสำหรับใช้งานแบบออฟไลน์
- ปุ่ม Reset Config รีเซ็ตเฉพาะค่าของผู้ใช้ ส่วนปุ่ม Update Game List อัปเดตเฉพาะรายชื่อเกมโดยไม่แตะ Settings, Targets หรือ Paths
- แยก **Start Minimized** และ **Run on Windows Startup** ออกจากกัน โดยแก้ Task Scheduler เฉพาะเมื่อค่า Startup เปลี่ยน
- เพิ่ม preset โปรเซสเกมยอดนิยม 97 รายการ ครอบคลุม Steam, Epic, Riot, Battle.net และเกมออนไลน์หลัก โดยผู้ใช้ยังเพิ่มหรือกำหนด policy เองได้
- แยก preset เกมออกจากรายการ Custom Programs เพื่อให้หน้า Optimizer โหลดเร็วและไม่รก พร้อม migration ครั้งเดียวที่ไม่เขียนทับค่าของผู้ใช้
- เพิ่มแท็บ **Supported Games** พร้อมช่องค้นหา สถานะแหล่งข้อมูล เวอร์ชัน และเวลาอัปเดตของแค็ตตาล็อกที่กำลังใช้งาน
- บันทึก `optimizer_config.ini` แบบ atomic ลดโอกาสไฟล์ config เสียหายเมื่อ UI และ Optimizer ทำงานพร้อมกัน
- เพิ่ม Auto Update Check ผ่าน GitHub Tags API แบบ background พร้อมแสดง Current Version, Latest Tag และสถานะในหน้า Settings
- ผู้ใช้กดตรวจสอบซ้ำหรือเปิดหน้า GitHub Release ได้เอง ระบบจะไม่ดาวน์โหลดหรือติดตั้งอัปเดตอัตโนมัติ
- เปิดโปรแกรมซ้ำจะเรียกหน้าต่างเดิมขึ้นมาจาก System Tray แทนการเปิด instance ใหม่
- เพิ่มการแจ้งเตือน Windows โดยใช้ไอคอนหลัก `icon.ico` และสามารถปิดได้จาก App Settings
- Dashboard แยกแท็บ **Performance** และ **Logs** ชัดเจน โดย Log ไม่เบียดข้อมูลสำคัญบนหน้าหลัก
- Performance แสดง P-Core/E-Core, RAM, GPU และตารางโปรแกรมที่ใช้ CPU/RAM/GPU สูงสุดแบบเรียลไทม์
- Logs ยังอยู่ใน Dashboard และแยกย่อยเป็น All Logs, Bot Live Chat และ Optimizer
- ปรับ WinGet Manager เป็น UI แบบกระชับ มีสถานะคำสั่ง ค้นหา/ติดตั้งด้วย Enter และป้องกันคำสั่งทำงานซ้อนกัน
- Build v3.6.13 ใช้โหมดโฟลเดอร์แยก: `dist/StreamerSuite/StreamerSuite.exe` และไฟล์ประกอบอยู่ใน `parts/` เพื่ออัปเดตเป็นส่วนได้ง่าย
- Installer v3.6.13 เป็น Setup `.exe` ไฟล์เดียว พร้อมไฟล์ SHA-256 สำหรับตรวจสอบความสมบูรณ์
- หน้า Optimizer เพิ่มโปรแกรมได้จากรายชื่อโปรเซสที่กำลังรัน พร้อมแยกโหมด Quick Add และ Manual Entry
- ปรับประสิทธิภาพ UI: ย้าย CPU/RAM/GPU monitoring และ process scan ไป background, cache topology และรวมการอัปเดต UI/log เป็นชุด
- Quick Add ค้นหาโปรเซสได้ทันทีขณะพิมพ์ และรีเฟรชรายการอัตโนมัติทุก 5 วินาที
- เปลี่ยนชื่อระบบอ่านแชทเป็น **Bot Live Chat**
- รองรับ YouTube Live, Twitch และ TikTok Live
- เพิ่ม Voice Provider 4 ระบบ: **Edge TTS**, **gTTS**, **Gemini API Voice** และ **OpenAI API Voice**
- Gemini/OpenAI เป็นฟีเจอร์ **อยู่ในขั้นทดลอง (Experimental)** และต้องใช้ API key
- รองรับ `GEMINI_API_KEY` และ `OPENAI_API_KEY` จาก environment variable
- เพิ่ม UI สองภาษา: **ไทย** และ **English (US)** พร้อมจำค่าภาษา
- ปรับหน้า Voice Settings ให้แสดงเฉพาะตัวเลือกของ provider ที่กำลังใช้งาน
- ยกระดับ Session isolation: แยก queue/cancellation/audio player ต่อรอบ ป้องกันเสียงเก่าซ้อนหลัง Stop → Start
- แก้ `Ctrl+V` วางข้อความซ้ำ

### Voice Providers

| Provider | การตั้งค่าหลัก | สถานะ |
|---|---|---|
| Edge TTS | เสียง Premwadee/Niwat | พร้อมใช้งาน |
| gTTS | ภาษาไทย/อังกฤษ | พร้อมใช้งาน |
| Gemini API | Model, Voice, API key, Voice Style | Experimental |
| OpenAI API | Model, Voice, API key, Style, Speed | Experimental |

> API key ที่กรอกผ่าน UI จะถูกบันทึกใน `config.ini` แบบข้อความปกติ หากไม่ต้องการบันทึก key ลงไฟล์ ให้ตั้งผ่าน environment variable แทน

**TDitbam Streamer Suite** คือเครื่องมือ All-in-One สำหรับสตรีมเมอร์ที่รวมระบบ **Chat-to-Speech (TTS)** และ **System Optimizer** เข้าด้วยกัน เพื่อให้การสตรีมของคุณลื่นไหลและมีปฏิสัมพันธ์กับผู้ชมได้ดีที่สุด

---

## ✨ คุณสมบัติหลัก (Key Features)

### 🔊 Bot Live Chat Multi-Platform
- **รองรับ 3 แพลตฟอร์มหลัก:** อ่านแชทจาก YouTube Live, Twitch และ TikTok Live พร้อมกัน
- **เสียงคุณภาพสูง:** ใช้เทคโนโลยี Edge-TTS ให้เสียงที่เป็นธรรมชาติ
- **แปลภาษาอัตโนมัติ:** รองรับการแปลแชทต่างชาติเป็นภาษาไทยทันที
- **Live Update:** ปรับเปลี่ยนเสียงและความหน่วง (Delay) ได้แบบเรียลไทม์โดยไม่ต้องรีสตาร์ทระบบ
- **ระบบกรองคำหยาบ:** มีระบบ Custom Filter ป้องกันคำไม่เหมาะสม

### 🚀 System Optimizer & Maintenance
- **CPU Core Management:** จัดการลำดับความสำคัญของโปรเซส (Process Priority)
- **P-Core / E-Core Optimization:** บังคับให้เกมรันบน P-Core เพื่อรีดประสิทธิภาพสูงสุด
- **Auto Junk Cleanup:** ล้างไฟล์ขยะในระบบอัตโนมัติเพื่อลดอาการกระตุก
- **Exclusion Logic:** ป้องกันการยุ่งเกี่ยวกับ Core 0 เพื่อความเสถียรของ Windows

### 💻 User Experience
- **Modern UI:** หน้าตาโปรแกรมสวยงาม ใช้งานง่ายด้วย CustomTkinter
- **System Tray:** ย่อโปรแกรมลง Tray มุมขวาล่างเพื่อประหยัดพื้นที่หน้าจอ
- **Context Menu:** รองรับการคลิกขวา (Cut, Copy, Paste) ทั่วทั้งโปรแกรม
- **Admin Elevation:** ขอสิทธิ์ผู้ดูแลระบบอัตโนมัติเพื่อให้ Optimizer ทำงานได้สมบูรณ์

---

## 🛠️ การติดตั้ง (Installation)

### สำหรับผู้ใช้งานทั่วไป (Standard Users)
1. ไปที่โฟลเดอร์ `installer/`
2. รันไฟล์ `TDitbam-Streamer-Suite-Setup-v3.6.13.exe`
3. ทำตามขั้นตอนการติดตั้งบนหน้าจอ

### สำหรับนักพัฒนา (Developers)
หากต้องการรันจาก Source Code:
```bash
# ติดตั้ง Library ที่จำเป็น
pip install -r requirements.txt

# รันโปรแกรม
python main.py
```

### สร้าง EXE และ Installer Parts
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
powershell -ExecutionPolicy Bypass -File .\build_release.ps1
```

หาก PowerShell ปัจจุบันไม่ได้รันเป็น Administrator สคริปต์จะเปิดหน้าต่าง UAC และเริ่ม build ใหม่ด้วยสิทธิ์ผู้ดูแลระบบอัตโนมัติ

- App แบบแยกไฟล์: `dist\StreamerSuite\StreamerSuite.exe` + `dist\StreamerSuite\parts\`
- Installer ไฟล์เดียว: `installer\TDitbam-Streamer-Suite-Setup-v3.6.13.exe`
- Checksum: `installer\TDitbam-Streamer-Suite-Setup-v3.6.13-SHA256.txt`

---

## 📖 วิธีการใช้งาน (Usage)
1. **Connections:** ใส่ Video ID หรือ Username ของแพลตฟอร์มที่ต้องการในหน้า Chat
2. **Settings:** เลือกเสียงและตั้งค่าความหน่วงที่ต้องการ (ปรับได้เรียลไทม์!)
3. **Optimizer:** เพิ่มชื่อไฟล์เกม (เช่น `valorant.exe`) เพื่อให้ระบบจัดการ Core ให้โดยอัตโนมัติ
4. **Start:** กดปุ่ม **START SYSTEM** ที่หน้า Dashboard เพื่อเริ่มทำงาน

---

## 📁 โครงสร้างไฟล์ที่สำคัญ
- `main.py`: จุดเริ่มต้นของโปรแกรม
- `core/`: เครื่องมือจัดการ TTS และระบบ Logger
- `gui/`: หน้าต่างการใช้งานและเมนูต่างๆ
- `optimizer/`: ระบบจัดการ CPU และการล้างไฟล์ขยะ
- `config.ini`: ไฟล์เก็บค่าตั้งค่าหลักของโปรแกรม
- `build_release.ps1`: ขอสิทธิ์ Administrator อัตโนมัติ แล้วสร้าง App EXE, โฟลเดอร์ `parts`, Setup EXE ไฟล์เดียว และไฟล์ SHA-256

---

## 📝 บันทึกการเปลี่ยนแปลง (Release Notes)
ดูรายละเอียดการอัปเดตล่าสุดได้ที่ [Release notes.txt](./Release%20notes.txt)

---

## 🤝 เครดิต (Credits)
- **Developer & Release Owner:** Tditbam
- **AI Development Assistance:** Gemini CLI และ OpenAI Codex
- **Runtime:** CustomTkinter, TikTokLive, edge-tts, deep-translator, pygame-ce, psutil, pystray, Pillow, gTTS และ pytchat
- **Voice/API Services:** Microsoft Edge Speech, Google Translate/gTTS, Gemini API และ OpenAI API
- **Build & Distribution:** Python, PyInstaller, Inno Setup, Git และ GitHub

ดูรายชื่อผู้พัฒนา เครื่องมือ บริการ ไลบรารี และหมายเหตุเครื่องหมายการค้าแบบเต็มได้ที่ [CREDITS.md](./CREDITS.md)

---
*Released under MIT License - 2026 TDitbam*

## CPU Stability Engine

เปิด **Optimizer → CPU Stability** แล้วเลือกโปรไฟล์

| โปรไฟล์ | การตั้งค่าขณะใช้ไฟ AC |
| --- | --- |
| Adaptive Stability | ใช้เพดานร่วมจากค่า Turbo สูงสุดที่ต่ำที่สุดของทุกกลุ่มคอร์ คูณตามประเภทเครื่อง แล้วปัดลงทีละ 100 MHz |
| Maximum Performance | ใช้ค่า 0 เพื่อยกเลิกเพดานความถี่ของ Windows |
| Custom | ใช้เพดาน P-Core และ E-Core แยกกันหรือใช้ค่าเดียวกัน พร้อมกำหนด Min/Max State, EPP และ Affinity |

Adaptive และ Maximum Performance ใช้ Min/Max State 100%, EPP 0% และทุกคอร์ที่ Windows อนุญาตสำหรับโปรเซสที่อยู่ในกฎของ Optimizer เมื่อเปิด Optimizer อยู่ ส่วนระดับ Process Priority ยังมาจากกฎเดิม สามารถเลือก **Optimizer Rules** ใน Custom เพื่อใช้ affinity ตามกฎเดิมทั้งหมด หากเครื่องมีหลาย Windows processor groups ตัวเลือก affinity ของ CPU Stability จะใช้กฎเดิมของ Optimizer เนื่องจากข้อจำกัดของ affinity mask

- ใช้สิทธิ์ Administrator เมื่อกด **Apply Settings** หรือ **Restore Settings** แอปอ่านค่ากลับหลังเปลี่ยนและคืนค่าที่เขียนไปแล้วหากตรวจพบความล้มเหลวหรือแผนพลังงานเปลี่ยนระหว่างดำเนินการ
- **Restore Settings** คืนค่า AC ที่สำรองตาม GUID เลือกแผนเดิมจากรายการเพื่อคืนค่าแผนที่ไม่ได้ใช้งานอยู่
- พิมพ์ชื่อในช่อง **Profile name** แล้วกด **Save Profile** เลือกชื่อจากรายการเพื่อเรียกใช้ และกด Apply เพื่อเปลี่ยนค่า โปรไฟล์และการสำรองเก็บในโฟลเดอร์ข้อมูลของโปรแกรม
- **Auto Apply on Startup** ปิดไว้ตั้งแต่ต้น เมื่อเปิดจะบันทึกโปรไฟล์ที่แสดงอยู่และใช้เมื่อ CPU และ GUID ของแผนพลังงานตรงกับตอนเปิดตัวเลือก
- ค่า Turbo อัตโนมัติมาจากรายการสเปกผู้ผลิตที่จับคู่กับ SKU และ Windows Efficiency Class ปัจจุบันครอบคลุม Intel Core Ultra 7 155H เมื่อ Windows แยกได้สาม Efficiency Classes, i5-13500HX, i7-12700/K, i3-14100, i5-14600K, i7-14700K/KF, i9-14900K และ AMD Ryzen 7 7800X3D และ 9700X สำหรับรุ่นอื่นให้กรอกความถี่สูงสุดตามสเปกผู้ผลิตใน Custom และใช้ **Recalculate Frequency** เพื่อตรวจข้อมูลใหม่
- หน้าจอแยกสเปก Turbo, เป้าหมายที่คำนวณ, เพดาน AC ที่อ่านกลับ และค่าประมาณความถี่ขณะทำงานของ Windows ช่อง Effective Clock, อุณหภูมิ, กำลังไฟ และ throttling แสดง N/A เมื่อไม่มีข้อมูลจากผู้เก็บ telemetry
- Frequency capping เป็นการตั้งเพดานผ่าน Windows ส่วนความถี่ขณะทำงานยังเปลี่ยนตามโหลดและข้อจำกัดฮาร์ดแวร์ ฟีเจอร์นี้ใช้เฉพาะการตั้งค่า AC ของ Windows และพร้อมใช้งานโดยไม่ต้องรีสตาร์ต ผลต่อ frametime ขึ้นอยู่กับเกม โหลด และเครื่อง

ข้อมูลอ้างอิง [Microsoft Windows Processor Power Management](https://learn.microsoft.com/en-us/windows-hardware/customize/power-settings/configure-processor-power-management-options), [Windows MaxFrequency](https://learn.microsoft.com/en-us/windows-hardware/customize/power-settings/options-for-perf-state-engine-maxfrequency), [Intel Core i5-13500HX](https://www.intel.com/content/www/us/en/products/sku/232156/intel-core-i513500hx-processor-24m-cache-up-to-4-70-ghz/specifications.html), [Intel Desktop 14th Gen](https://www.intel.com/content/www/us/en/products/docs/processors/core/core-14th-gen-desktop-brief.html) และ [AMD Ryzen 7 7800X3D](https://www.amd.com/en/products/processors/desktops/ryzen/7000-series/amd-ryzen-7-7800X3d.html)

### เปิด–ปิดการกำหนดคอร์รายเกม

ใน **Optimizer → Programs** หรือ **Supported Games** เลือก **Follow stability profile** (ค่าเริ่มต้น) เพื่อให้โปรไฟล์เลือกคอร์ เมื่อไม่มีโปรไฟล์กำหนดคอร์จะใช้กฎเกม เลือก **Use game core rule** เพื่อยึดกฎของเกมนั้นแม้โปรไฟล์เลือกทุกคอร์ หรือ **Affinity off** เพื่อปิดการกำหนดคอร์ของเกม การเปลี่ยนมีผลกับรอบถัดไปของ Optimizer และยังใช้ Process Priority ตามกฎเดิม เมื่อปิด ระบบจะคืน affinity เดิมหากค่าปัจจุบันยังตรงกับที่แอปเคยตั้งไว้

### Two-Stage Adaptive Ceiling

1. **Initial Stability Cap** ใช้ค่า Turbo ที่ยืนยันได้ คูณ 90% สำหรับโน้ตบุ๊กและเครื่องที่ระบุประเภทไม่ได้ หรือ 95% สำหรับเดสก์ท็อป แล้วปัดลงทีละ 100 MHz ด้วยจำนวนเต็ม เช่น E-Core Turbo 3,500 MHz บนโน้ตบุ๊กจะได้เพดาน 3,100 MHz
2. **Live trim** เปิดใช้โดยระบุพาธเต็มไปยังไฟล์ JSON ของผู้เก็บข้อมูล แล้วกด Apply ใน Adaptive Stability ระบบอ่านข้อมูลทุก 2 วินาทีและเว้นอย่างน้อย 30 วินาทีระหว่างการเปลี่ยนเพดาน ลด 100 MHz เมื่อพบความไม่เสถียร 3 ช่วงติดต่อกัน และคืน 100 MHz เมื่อสัญญาณนิ่ง 12 ช่วงติดต่อกัน ลดรวมได้สูงสุด 300 MHz โดยมีพื้นขั้นต่ำ 500 MHz และคืนได้ถึงเพดานเริ่มต้น

ไฟล์ต้องอยู่บนเครื่องเดียวกันและเขียนทับแบบ atomic จากผู้เก็บข้อมูลที่เชื่อถือได้ทุกประมาณ 2 วินาที แหล่งข้อมูลภายนอกเป็นส่วนที่ต้องจัดให้พร้อมก่อนใช้ live trim รุ่นนี้ ตัวอย่างโครงสร้างข้อมูลต่อช่วง

```json
{
  "timestamp": 0,
  "thermal_throttling": false,
  "power_limit_throttling": false,
  "cpu_bound": true,
  "spike_ratio": 0.01,
  "frametime_variance_ms2": 4.0
}
```

ผู้เก็บข้อมูลจะส่ง `effective_clock_mhz`, `cpu_temperature_c` และ `cpu_package_power_w` เพิ่มได้เมื่อวัดได้จริงเพื่อแสดงในหน้าจอ แทน `timestamp` ด้วย Unix time ณ สิ้นช่วง ข้อมูลเกิน 8 วินาที ค่าซ้ำ หรือข้อมูลที่ไม่ครบจะไม่สร้างคำสั่งปรับใหม่ ตัวเลขในตัวอย่างใช้แสดงรูปแบบไฟล์เท่านั้น ให้คำนวณ `spike_ratio` เป็นสัดส่วนเฟรมที่ช้ากว่า 2 เท่าของ median ของช่วง เกณฑ์ขาลงคือ throttling หรือเมื่อ workload เป็น CPU-bound และสัดส่วน spike ตั้งแต่ 5% หรือ variance ตั้งแต่ 9 ms² เกณฑ์ขาขึ้นคือไม่มี throttling สัดส่วน spike ไม่เกิน 1% และ variance ไม่เกิน 4 ms² หากแยก CPU-bound จาก GPU-bound ไม่ได้ ให้ส่ง `cpu_bound: false` ใช้ **Restore Settings** เพื่อหยุด live trim และคืนค่า AC เดิม พร้อมปิด Auto Apply ของแผนนั้น

Windows Efficiency Class ใช้จัดกลุ่มคอร์ ส่วนเพดาน Turbo อ่านจากรายการสเปกผู้ผลิตในแอปเท่านั้น เครื่องที่รวม LP E-Core กับ E-Core หรือเครื่อง AMD Multi-CCD ที่ไม่มีเพดานยืนยันรายกลุ่มให้ใช้ Custom โดยเลือกค่าต่ำสุดที่ยืนยันได้ในกลุ่มที่ Windows ควบคุมร่วมกัน ทั้ง IPC, cache และ CCD topology ยังมีผลต่อการเลือกคอร์ [สเปก Intel Core Ultra 7 155H](https://www.intel.com/content/www/us/en/products/sku/236847/intel-core-ultra-7-processor-155h-24m-cache-up-to-4-80-ghz/specifications.html) · [Windows PowerDeterminePlatformRoleEx](https://learn.microsoft.com/en-us/windows/desktop/api/powerbase/nf-powerbase-powerdetermineplatformroleex)

### แผนทดสอบ A/B สำหรับ Frametime

ปิด Live trim ในรอบแรกเพื่อแยกผลของเพดานแบบคงที่จาก affinity เก็บค่าแผนไฟเดิมก่อนเริ่ม สำหรับ C และ D ให้ใช้ Custom โดยคง Min/Max State และ EPP ให้ตรงกับ baseline แล้วเปลี่ยนเฉพาะเพดานความถี่ หาก baseline ของแต่ละ Efficiency Class ต่างกันจน Custom ทำซ้ำไม่ได้ ให้ใช้แผนทดสอบที่อ่านกลับแล้วตรงกันทุกค่าระหว่าง A–D ยกเว้นเพดานและ affinity ที่กำลังเปรียบเทียบ

| รอบ | เพดานความถี่ | Affinity ของเกม |
| --- | --- | --- |
| A | ค่าเดิม | P-Core |
| B | ค่าเดิม | ทุกคอร์ |
| C | จำกัดด้วยเป้าหมายเดียวกัน | P-Core |
| D | จำกัดด้วยเป้าหมายเดียวกัน | ทุกคอร์ |

- รัน 3–5 รอบต่อแบบและสลับลำดับรอบ ใช้ฉาก ความละเอียด FPS cap การตั้งค่า OBS ภาระ Discord/เบราว์เซอร์ และอุณหภูมิเริ่มต้นใกล้เคียงกัน ตรวจ affinity ของเกมและเพดาน AC ก่อนจับข้อมูลทุกครั้ง
- บันทึก Average FPS, 1% Low และ 0.1% Low จากเฟรมที่ช้าที่สุดตามสัดส่วน, P99 Frametime, variance, spike count และอัตรา spike ใช้ตัวจับเฟรมและนิยามตัวชี้วัดเดียวกันตลอด [PresentMon CSV](https://github.com/GameTechDev/PresentMon/blob/main/README-ConsoleApplication.md)
- เก็บ CPU Effective Clock, อุณหภูมิ, Package Power, thermal/power throttling, GPU utilization, VRAM และ encoder load พร้อมช่วงเวลาเดียวกับข้อมูลเฟรม ค่าที่อ่านไม่ได้ให้คงเป็น N/A
- เปรียบเทียบ A กับ C และ B กับ D เพื่อวัดผลของเพดาน จากนั้นเปรียบเทียบ A กับ B และ C กับ D เพื่อวัดผลของ affinity รายงานค่ามัธยฐานและช่วงระหว่างรอบ เมื่อเลือกแบบที่เสถียรแล้วจึงทดสอบแบบเดิมซ้ำด้วย Live trim เปิดและปิด เพื่อแยกผลของการปรับระหว่างเล่น

### การอ่านค่าเซนเซอร์ CPU

ช่อง **Sensor source** แสดงว่าแอปอ่านค่าจากที่ใด การอ่านเซนเซอร์ทำงานเมื่อเปิดแท็บ CPU Stability และไม่ต้องกด Apply หรือเปิด Live Trim

- หากใช้ LibreHardwareMonitor ที่เปิดเซิร์ฟเวอร์สำหรับดูเซนเซอร์อยู่ ให้จำกัดการฟังไว้ที่ `127.0.0.1:8085` แอปส่งเฉพาะคำขออ่าน `/data.json` และจะแสดง CPU Package Temperature, CPU Package Power และค่า Effective Clock เฉลี่ยเมื่อพบเซนเซอร์ที่ระบุชัดเจน [LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor)
- เปิด Sensors และ Shared Memory Support ใน HWiNFO ที่ติดตั้งแยกเพื่อดู Average Effective Clock และสถานะ Package/Ring Thermal Throttling กับ Power Limit Exceeded เมื่อ CPU ส่งค่า การอ่านผ่าน RAM ไม่สร้างไฟล์ log เซนเซอร์ ค่าที่ขาดจะอ่านจาก LibreHardwareMonitor ได้ รุ่น HWiNFO64 ฟรีจำกัดการเปิด shared memory ครั้งละ 12 ชั่วโมง และผู้ผลิตกำหนดสิทธิ์การใช้งานเชิงพาณิชย์แยกต่างหาก [เงื่อนไข HWiNFO](https://www.hwinfo.com/licenses/)
- หากมีตัวเก็บเซนเซอร์ที่ส่ง JSON อยู่แล้ว กรอกพาธเต็มในช่อง **Read-only sensor JSON** ข้อมูลต้องมี `timestamp` แบบ Unix time และอัปเดตภายใน 8 วินาที โดยส่งเฉพาะฟิลด์เซนเซอร์ที่วัดได้ เช่น `cpu_temperature_c`, `effective_clock_mhz`, `cpu_package_power_w`, `thermal_throttling` และ `power_limit_throttling` สองฟิลด์สุดท้ายใช้ true/false
- ค่าเซนเซอร์ที่แหล่งข้อมูลไม่ได้ส่งจะยังขึ้น N/A ค่าความถี่ P-Core/E-Core ที่ Windows ประมาณไว้จะแสดงในบรรทัดของตัวเอง แหล่งอ่านอย่างเดียวนี้ไม่ส่งข้อมูลเข้าสู่อัลกอริทึม Live Trim
