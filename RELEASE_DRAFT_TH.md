# TDitbam Streamer Suite v3.6.5

รุ่นนี้เน้นแก้ปัญหาระบบเสียงและเพิ่มความเสถียรของการอัปเดตรายชื่อเกม โดยไม่เปลี่ยนการตั้งค่า Optimizer ที่ผู้ใช้กำหนดเอง

## แก้ไข Bot Live Chat และระบบเสียง

- อัปเดต **edge-tts เป็น 7.3.1** เพื่อรองรับการยืนยันตัวตน Edge Read Aloud รุ่นใหม่ และแก้ปัญหา `403 Invalid response status` ที่เกิดกับรุ่น 7.2.8
- เพิ่ม timeout 4 วินาทีต่อการสร้างเสียงจาก Edge TTS เพื่อไม่ให้ worker ค้างเมื่อบริการเครือข่ายไม่ตอบกลับ
- retry Edge TTS สูงสุด 2 ครั้ง และสลับไปใช้ **gTTS** อัตโนมัติหาก Edge TTS ใช้งานไม่ได้
- เมื่อ Edge TTS ตอบ 401/403 ระบบจะข้าม retry ที่ไม่จำเป็นและใช้ gTTS ทันที
- แก้คิวเสียงสะสม: ระบบจะข้ามช่วงเว้นวรรคหลังข้อความและช่วงหน่วงเปลี่ยนผู้พูดเมื่อยังมีเสียงรออยู่ในคิว
- จำกัด delay ต่ออักษร, delay สูงสุด และ delay เปลี่ยนผู้พูดให้อยู่ในช่วงที่ไม่ทำให้แชทล่าช้าผิดปกติ
- เพิ่มการป้องกัน Google Translate rate limit สำหรับ Auto Translate:
  - จำกัดคำขอสูงสุด 4 ครั้งต่อวินาที
  - cache ข้อความที่เคยแปลเพื่อลดคำขอซ้ำ
  - เมื่อ Google ตอบ rate limit ระบบจะพัก 30 วินาที และอ่านข้อความต้นฉบับต่อโดยไม่ส่งคำขอซ้ำ

## Update Game List

- เปลี่ยนแหล่งข้อมูลรายชื่อเกมเป็น `optimizer-config.ini` บน GitHub
- ระบบอ่านเฉพาะ section `[PopularGames]` และตรวจสอบ policy/ชื่อไฟล์ `.exe` ก่อนนำไปใช้
- รองรับเวอร์ชันรายการจาก `[Presets]` และแสดงข้อมูลผ่าน Supported Games ตามเดิม
- การกด **Update Game List** จะอัปเดตเฉพาะรายชื่อเกม ไม่เปลี่ยน Settings, Targets หรือ Paths ของผู้ใช้
- คง `popular-games-cache.json` เป็นรายการล่าสุดที่ตรวจสอบผ่าน สำหรับใช้งานเมื่อออฟไลน์หรือดาวน์โหลดไม่สำเร็จ

## Build และ Installer

- อัปเดต Application Version, File Version และ Product Version เป็น **3.6.5**
- ชื่อไฟล์ installer: `TDitbam-Streamer-Suite-Setup-v3.6.5.exe`
- Build แบบ PyInstaller one-folder: `StreamerSuite.exe` และโฟลเดอร์ `parts`
- Inno Setup สร้าง installer แบบไฟล์เดียว พร้อมไฟล์ SHA-256 สำหรับตรวจสอบความสมบูรณ์

## การตรวจสอบ

- ตรวจสอบการดาวน์โหลดและแปลงรายชื่อเกมจาก URL จริงสำเร็จ: 99 เกม
- ผ่านชุดทดสอบ Game List และ Translation Rate Limiter รวม 16 รายการ

---

Release draft prepared on: 14 พฤศจิกายน 2569
Project Owner: Tditbam
Development Assistance: OpenAI Codex

## CPU Stability Engine — v3.6.6 และ v3.6.7

- เพิ่มแท็บ CPU Stability ใน Optimizer พร้อมโปรไฟล์ Adaptive Stability, Maximum Performance และ Custom
- เพิ่มการตรวจ Efficiency Class, คำนวณเพดานจากสเปก Turbo ที่ตรวจสอบได้, บันทึกโปรไฟล์ และเลือกใช้โปรไฟล์เมื่อเปิดแอป
- เพิ่มการสำรอง อ่านกลับ และคืนค่า AC ตาม GUID ของแผนพลังงาน พร้อมติดตาม CPU และแผนพลังงานในหน้าจอ
- เชื่อมตัวเลือก affinity กับ Optimizer เดิมและคง priority ตามกฎของโปรเซส
- เพิ่มสวิตช์เปิด–ปิดการกำหนดคอร์รายเกมใน Programs และ Supported Games พร้อมบันทึกตามชื่อไฟล์ executable
- ปรับ Adaptive เป็นเพดานเริ่มต้นตามประเภทเครื่องในขั้น 100 MHz และเพิ่ม Live trim แบบ opt-in จาก telemetry ภายนอก พร้อม cooldown และ rollback
- เพิ่มสเปก Turbo สำหรับ Intel Core Ultra 7 155H ที่ตรวจได้สามคลาสและ AMD Ryzen 7 9700X พร้อมแผนทดสอบ frametime A/B แบบสี่รูปแบบ

## v3.6.8 — ลดดีเลย์ YouTube Live Chat

- ส่งข้อความสดเข้าคิว TTS ทันทีเมื่อได้รับชุดข้อมูล และใช้ช่วงรอที่ YouTube แจ้งสำหรับการดึงชุดถัดไป
- อ่านแชทย้อนหลังตามจังหวะเดิมและเก็บประวัติข้อความล่าสุดสำหรับกันซ้ำเมื่อเชื่อมต่อใหม่

## v3.6.9 — ลดการเขียน Log ลงดิสก์

- รวมรายการ log ใน RAM แล้วเขียนไฟล์เป็นชุดทุก 60 วินาทีเมื่อมีรายการค้าง โดยไม่ตั้งรอบเขียนตอนคิวว่าง
- แสดง log บนหน้าจอตามเดิมและบันทึกรายการค้างเมื่อปิดตามปกติ

## v3.6.10 — อ่านเซนเซอร์ CPU แยกจาก Live Trim

- เพิ่มการอ่านจาก LibreHardwareMonitor บน loopback และไฟล์ JSON แบบอ่านอย่างเดียว
- แสดงแหล่งเซนเซอร์และระบุเมื่อเชื่อมต่อไม่ได้หรือข้อมูลหมดอายุ

## v3.6.11 — กฎคอร์รายเกมและเซนเซอร์ HWiNFO

- เลือกตามโปรไฟล์ ใช้กฎคอร์ของเกม หรือปิด affinity แยกตาม executable ได้ และตรวจชื่อกฎกับ mask ใน Optimizer Log ได้
- เพิ่ม HWiNFO Shared Memory สำหรับค่าเซนเซอร์ CPU แบบอ่านอย่างเดียว รองรับการอ่านร่วมกับ LibreHardwareMonitor

## v3.6.12 — คืนค่า Windows ทั้งเครื่อง

ที่ **Optimizer → CPU Stability** กด **Restore Windows defaults** เพื่อคืนเพดานความถี่, Minimum/Maximum Processor State และ EPP ตามค่า AC ก่อนแอปปรับในทุก Power Plan ที่มีข้อมูลสำรอง ระบบอ่านค่ากลับจาก Windows ก่อนลบรายการสำรองของแต่ละแผน หากคืนบางแผนไม่ได้จะเก็บรายการนั้นไว้ให้ลองอีกครั้ง

ปุ่มนี้หยุด Live Trim ปิด Auto Apply on Startup และพักการกำหนดคอร์และ Priority ของ Optimizer ทุกเกม เมื่อมีค่าเดิมจากเซสชันนี้ แอปจะคืนค่าที่แอปยังเป็นผู้กำหนดอยู่ สำหรับเกมที่เปิดค้างมาจากรุ่นเก่า ให้เปิดเกมใหม่เพื่อรับค่าเริ่มต้นจาก Windows อีกครั้ง เปิด **Apply game core and priority rules** เมื่อต้องการใช้กฎเกมที่บันทึกไว้อีกครั้ง
