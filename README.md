# 🎙️ TDitbam Streamer Suite (v3.9.0)

## v3.9.0 — หน้าตาใหม่ด้วย Qt Quick (QML) ย่อ/คืนหน้าต่างได้ทันที

- เปลี่ยน UI จาก CustomTkinter เป็น PySide6 + Qt Quick (QML) วาดผ่าน Direct3D 11 (Qt RHI) หากการ์ดจอใช้ไม่ได้จะเปลี่ยนไปใช้ WARP หรือ Software renderer อัตโนมัติ
- ย่อและคืนหน้าต่างโดยไม่สร้าง UI ใหม่ ทุกหน้าที่เปิดแล้วถูกเก็บไว้ ระหว่างย่อหรือซ่อนลง Tray จะหยุดตัวจับเวลาและการวาด UI แต่ Optimizer, อ่านแชท และไมโครโฟนมือถือยังทำงานตามปกติ
- Dashboard อัปเดต CPU ทุก 250 ms, RAM และกราฟทุก 500 ms, รายชื่อโปรแกรมทุก 1 วินาที เฉพาะตอนเปิดหน้า Dashboard อยู่ การวัด GPU ไม่หน่วงการวัด CPU อีกต่อไป
- เพิ่มสวิตช์ "Interface animations" ใน App Settings สำหรับปิดแอนิเมชันเพื่อลดการใช้ CPU/GPU
- ฟีเจอร์ ไฟล์ตั้งค่า และตำแหน่ง AppData เหมือนเดิมทั้งหมด UI เดิมยังเรียกใช้ได้ชั่วคราวด้วย `--legacy-ui`


## v3.8.4 — แก้ตัวติดตั้งเปิดโปรแกรมไม่ได้ตอนติดตั้งเสร็จ

- ตัวติดตั้งเปิดโปรแกรมด้วยสิทธิ์ผู้ดูแลระบบ (admin) ตอนติดตั้งเสร็จ ก่อนหน้านี้ขั้น "เปิดโปรแกรม" รันแบบไม่มีสิทธิ์ admin จึงขึ้น error ว่าเปิดโปรแกรมไม่ได้ เพราะ StreamerSuite.exe ต้องใช้สิทธิ์ admin
- ตัวติดตั้งติดตั้งแบบผู้ดูแลระบบเท่านั้น ไม่มีตัวเลือกติดตั้งเฉพาะผู้ใช้

## v3.8.3 — สลับ USB ⇄ Wi-Fi อัตโนมัติ และเสียงแจ้งเตือน

- **USB ก่อนเสมอ, Wi-Fi สำรอง** (ติ๊ก "สลับไป Wi-Fi เมื่อ USB หลุด" ในหน้าไมโครโฟนมือถือ): ดึงสาย USB ออก ไมโครโฟน แชร์หน้าจอ และเว็บแคม ย้ายไปใช้ Wi-Fi ทันที และกลับมาใช้ USB ทันทีเมื่อเสียบสายกลับ (ตรวจทุก 1 วินาที) โปรแกรมเปิด ADB TCP/IP ผ่าน USB ให้เฉพาะตอนมือถือว่าง ไม่ตัดเสียงหรือภาพที่กำลังทำงาน
- **ดีเลย์ 10 ms ตอนใช้ USB** (ตั้งได้ที่ "บัฟเฟอร์เสียงตอนใช้ USB") ส่วน Wi-Fi ใช้บัฟเฟอร์เสียงเดิมเพื่อกันเสียงขาด
- **เสียงแจ้งเตือน gTTS** ทุกเหตุการณ์ของมือถือ: ต่อ USB/Wi-Fi, USB หลุด/กลับมา, Wi-Fi สำรองพร้อม, มือถือหลุด, เชื่อมต่อใหม่, ขออนุญาต USB debugging, ไมโครโฟน/แชร์หน้าจอ/กล้อง เริ่ม-หยุด-มีปัญหา (ไทยหรืออังกฤษตามภาษาโปรแกรม เก็บไฟล์เสียงไว้ใช้ซ้ำ ไม่ตัดเสียงอ่านแชท)
- แชร์หน้าจอและเว็บแคมเปิดใหม่บนการเชื่อมต่อที่ใช้อยู่เองเมื่อสายหลุด แต่ถ้าผู้ใช้ปิดหน้าต่างเองจะไม่เปิดกลับ

## v3.8.2 — ใช้ USB ADB ก่อน แล้วค่อยใช้ Wi-Fi

- โหมด "ตรวจหาอัตโนมัติ" และ "USB to Wi-Fi" เชื่อมต่อตามลำดับ: **1) USB ADB** → **2) Wi-Fi ที่ต่ออยู่แล้ว** → **3) ต่อ Wi-Fi ใหม่ไปที่ IP และพอร์ตเดิม** (ก่อนหน้านี้ หลังกด USB to Wi-Fi ครั้งเดียว โปรแกรมจะไปใช้ Wi-Fi ตลอดแม้เสียบสายอยู่)
- ถ้าต่อ Wi-Fi อยู่แล้วเพิ่งเสียบสาย USB ของมือถือเครื่องเดิม โปรแกรมจะย้ายไปใช้ USB เอง เฉพาะตอนไมค์ไม่ได้ทำงาน (ไม่ตัดเสียงกลางคัน) และไม่สลับไปใช้มือถือเครื่องอื่นที่เสียบ USB
- โหมด "USB ADB" ใช้ USB อย่างเดียว ส่วนโหมดจับคู่ Wireless Debugging และเชื่อมต่อด้วย IP เอง ใช้ Wi-Fi เหมือนเดิม

## v3.8.1 — แชร์หน้าจอมือถือ + เสียงมือถือเข้าคอม

- เมนูใหม่ **แชร์หน้าจอมือถือ** แยกจากไมโครโฟนมือถือ: แสดงหน้าจอมือถือเป็นหน้าต่าง "TDitbam Phone Screen" บนคอม ควบคุมด้วยเมาส์และคีย์บอร์ดได้ เลือกความละเอียด (ตามมือถือ / 720p / 1080p / 1440p) เฟรมเรต 30–120 และบิตเรต 4–24 Mbps มีตัวเลือกไม่ให้มือถือพักหน้าจอ และปิดจอมือถือระหว่างแชร์
- **เสียงมือถือเข้าคอม** (Android 11 ขึ้นไป): เสียงออกที่คอมอย่างเดียว, เสียงออกทั้งคอมและมือถือ (Android 13 ขึ้นไป) หรือเฉพาะภาพ และเลือกลำโพงปลายทางได้ (ลำโพงหลักของ Windows, หูฟัง, CABLE Input ฯลฯ) โดยไม่เปลี่ยนอุปกรณ์เสียงหลักของ Windows
- การแชร์หน้าจอใช้ scrcpy อีกชุดแยกไว้ใน %LOCALAPPDATA% เพราะ Windows จำลำโพงตามไฟล์โปรแกรม ทำให้ไมค์ส่งเข้า CABLE Input ต่อไปได้ ขณะที่เสียงเกมออกลำโพงพร้อมกัน
- มีขั้นตอนใช้กับ OBS: Window Capture สำหรับภาพ และ Application Audio Capture สำหรับเสียง (ไม่บังคับใช้ OBS)

## v3.8.0 — ติดตั้ง VB-CABLE ในตัว และเว็บแคมจากมือถือ

- **VB-CABLE ในตัว**: ตัวติดตั้งมีตัวเลือก "ติดตั้ง VB-CABLE" (ติ๊กไว้ให้เมื่อเครื่องยังไม่มี) และในหน้าไมโครโฟนมือถือมีปุ่ม **ติดตั้ง VB-CABLE** ใช้ตัวติดตั้งต้นฉบับของ VB-Audio ตรวจลายเซ็นดิจิทัลก่อนรัน ขอสิทธิ์ผู้ดูแลระบบเฉพาะตอนติดตั้งไดรเวอร์ ไม่ปิดระบบความปลอดภัยของ Windows และถอนโปรแกรมแล้ว VB-CABLE ยังอยู่
- ตรวจสถานะ VB-CABLE จากตัวตนของไดรเวอร์ผ่าน Windows Core Audio (ไม่ดูแค่ชื่ออุปกรณ์): ยังไม่ได้ติดตั้ง / กำลังติดตั้ง / ต้องรีสตาร์ท / อุปกรณ์ถูกปิดใช้งาน / ติดตั้งไม่สำเร็จ / พร้อมใช้งาน
- **มาตรวัดระดับเสียง** บน CABLE Input และปุ่ม **ทดสอบไมโครโฟน** (ฟัง 5 วินาทีแล้วบอกว่ามีเสียงเข้าหรือไม่)
- จำกัดจำนวนครั้งเชื่อมต่อใหม่อัตโนมัติ (ค่าเริ่มต้น 10 ครั้ง, 0 = ไม่จำกัด)
- **เว็บแคมจากมือถือ**: เปิดกล้องหน้า/หลังของมือถือผ่าน scrcpy (Android 12 ขึ้นไป) เลือกความละเอียด อัตราส่วน และ fps ได้ แล้วใช้ OBS Window Capture + OBS Virtual Camera เพื่อให้ Discord, Zoom, Meet เห็นเป็นกล้อง ปุ่ม **เปิด OBS + Virtual Camera** ช่วยเปิดให้
- ตัวติดตั้งรวม scrcpy + ADB มาให้แล้ว และมีหน้าประกาศซอฟต์แวร์บุคคลที่สาม (หน้า เกี่ยวกับ ในการตั้งค่า และ THIRD_PARTY_NOTICES.txt)

VB-CABLE Virtual Audio Driver พัฒนาโดย VB-Audio Software — Donationware — https://vb-audio.com/Cable/ (VB-CABLE is a donationware, all participations are welcome.)

## v3.7.1 — ส่งเสียงไมโครโฟนมือถือไปที่ CABLE Input ด้วยปุ่มเดียว

- เพิ่มปุ่ม **ส่งเสียง scrcpy ไปที่ CABLE Input** ในหน้าไมโครโฟนมือถือ ตั้งอุปกรณ์เอาต์พุตเฉพาะของ scrcpy แบบเดียวกับ Volume Mixer ของ Windows โดยไม่เปลี่ยนอุปกรณ์เสียงเริ่มต้นและโปรแกรมอื่น
- ยืนยันผลโดยอ่านค่ากลับจาก Windows ก่อนแจ้งว่าสำเร็จ หากตั้งไม่ได้จะแนะนำให้ตั้งใน Volume Mixer แทน Windows จำค่านี้ไว้สำหรับการเปิด scrcpy ครั้งต่อไป
- หากยังไม่ได้ติดตั้ง VB-CABLE ปุ่มจะเปิดหน้าดาวน์โหลด https://vb-audio.com/Cable/
- เพิ่มแถว **อุปกรณ์เอาต์พุตของ scrcpy** ในหน้าสถานะ

## v3.7.0 — ไมโครโฟนมือถือ (Mobile Microphone)

ใช้โทรศัพท์ Android เป็นไมโครโฟนของ Windows ผ่าน scrcpy + ADB โดยไม่ต้องลงแอปบนมือถือและไม่ต้องพิมพ์คำสั่ง CMD

- เมนูใหม่ **ไมโครโฟนมือถือ** รองรับ 5 โหมด: USB ADB, USB เป็น Wi-Fi (ADB TCP/IP แบบเดิม), Wireless Debugging (จับคู่), เชื่อมต่อด้วย IP เอง และตรวจหาอัตโนมัติ
- ปุ่ม **USB to Wi-Fi (อัตโนมัติ)**: ตรวจอุปกรณ์ USB → รอการอนุญาต → ตรวจหา IP (ไม่ยึดชื่อ wlan0) → `adb tcpip 5555` → รอ Transport → `adb connect` → ยืนยันว่าเป็นเครื่องเดียวกัน (ro.serialno) → บันทึกข้อมูล พร้อมแถบความคืบหน้าและปุ่มยกเลิก
- ปุ่มเปิด/ปิด ADB TCP/IP แยกจากปุ่มตัดการเชื่อมต่อ (`adb usb` แล้วตรวจว่าการเชื่อมต่อไร้สายหายไปจริง) และแสดงคำเตือนความปลอดภัยก่อนเปิด TCP/IP ครั้งแรก
- Wireless Debugging: แยกพอร์ตจับคู่กับพอร์ตเชื่อมต่อ ไม่บันทึกรหัสจับคู่ และค้นหาพอร์ตใหม่ผ่าน mDNS เมื่อโทรศัพท์รีสตาร์ท
- ส่งเฉพาะเสียง (`--no-video --no-control --no-window`) ใช้ `-s SERIAL` ของเครื่องที่เลือกเสมอ เลือกแหล่งเสียง/Codec ตามที่ scrcpy ที่ติดตั้งรองรับ บัฟเฟอร์ 20–1000 ms (ค่าเริ่มต้น 200 ms) พร้อมตั้งค่าขั้นสูง: บัฟเฟอร์เอาต์พุต, บิตเรต (เฉพาะ Opus/AAC), Require Audio
- เชื่อมต่อใหม่อัตโนมัติ (หน่วง 1, 2, 5 … สูงสุด 30 วินาที) ถ้า TCP/IP ถูกปิดหลังรีสตาร์ทโทรศัพท์ จะแสดงสถานะ **ต้องตั้งค่าผ่าน USB** แทนการพยายามเปิดเอง
- แสดงสถานะ ADB, การอนุญาต, USB/Wi-Fi, TCP/IP, scrcpy, ระยะเวลาเชื่อมต่อ, จำนวนครั้งที่เชื่อมต่อใหม่, CPU/RAM ของโปรเซส โดยแยก "โปรเซสทำงาน" ออกจาก "สัญญาณเสียง" ซึ่งไม่ได้วัด
- ตรวจหา adb/scrcpy/scrcpy-server/DLL ในเครื่อง เลือกไฟล์เอง หรือดาวน์โหลดจาก GitHub ทางการ (ตรวจ SHA-256) ไม่สั่ง `adb kill-server` และปิดเฉพาะ scrcpy ที่โมดูลเปิดเอง
- แนะนำให้ตั้ง Output ของ scrcpy เป็น **CABLE Input** ใน Volume Mixer แล้วเลือก **CABLE Output** เป็นไมโครโฟนใน OBS/Discord โปรแกรมไม่เปลี่ยนอุปกรณ์เสียงเริ่มต้นและไม่ติดตั้งไดรเวอร์
- ต้องใช้ Android 11 ขึ้นไป และ scrcpy 2.0 ขึ้นไป (แหล่งเสียงไมโครโฟนแบบอื่นนอกจาก Default ต้องใช้ scrcpy 3.0+)
- เพิ่มตัวเลือก **ย่อไปที่ System Tray** (ค่าเริ่มต้นเปิดเหมือนเดิม) และเมนู Tray สำหรับเริ่ม/หยุดไมโครโฟนมือถือ

## v3.6.14 — MSI Afterburner CPU clock Live Trim

การวัดความนิ่งตัดเศษ GHz หลังทศนิยมตำแหน่งแรก เช่น 3.100–3.199 GHz นับเป็น 3.1 GHz เหมือนกัน คำสั่ง Windows ยังคงใช้จำนวนเต็ม MHz

- หน้า CPU Stability และ Live Trim อ่านไฟล์ HML ของ MSI Afterburner โดยไม่อ่าน HWiNFO หรือ LibreHardwareMonitor และไม่เริ่ม PresentMon
- เลือกไฟล์ที่กำลังบันทึก เช่น `D:\HardwareMonitoring.hml` แล้วกด Apply Settings เพื่อใช้ Live Trim ข้อมูล clock ต้องใหม่ไม่เกิน 8 วินาที
- แสดงความถี่ P-Core/E-Core จากเธรดที่มี clock สูงสุดในแต่ละกลุ่ม ไม่ใช้ค่าประมาณ Windows แทนเซนเซอร์; ข้อมูลทุกเธรดในกลุ่มต้องครบ
- นับความนิ่งของ GHz แยกตามกลุ่มคอร์ โดยช่วงสูงสุด–ต่ำสุดของ clock ล่าสุดไม่เกิน 5% ของมัธยฐานถือว่านิ่ง ครบ 1 รอบเพิ่มเพดาน 100 MHz; หาก clock ตกอย่างน้อย 10% จากมัธยฐานของ 3 ตัวอย่างก่อนหน้า หรือตรวจพบ CPU throttling ลด 100 MHz ในรอบข้อมูลนั้น ไม่รอครบ 3 รอบและไม่นับ FPS/frametime
- ใช้ cooldown 5 วินาที ขั้นต่ำ 3100 MHz (Adaptive ที่เริ่มต่ำกว่านี้ยังใช้ค่าเริ่มต้นเป็นขั้นต่ำ) และไม่เกิน Turbo สูงสุดของแต่ละกลุ่ม รอบอ่านข้อมูลอาจห่างกว่า 5 วินาที ความถี่ต่ำแต่นิ่งจึงไม่ทำให้ลดเพดาน แต่ GHz ที่ตกอาจเกิดจากโหลดลดลงได้ ไม่ใช่หลักฐานยืนยันว่าเกมกระตุก

## v3.6.13 — EasyDonate

ปุ่มโดเนทเปิดหน้า EasyDonate ของ TDitbam ในเบราว์เซอร์

ระบบเซนเซอร์ปัจจุบันใช้ MSI Afterburner ตามรายละเอียดด้านบน ข้อมูลรุ่นเก่าด้านล่างเป็นประวัติการเปลี่ยนแปลง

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
- **Modern UI:** หน้าตาแบบ Windows 11 Dark ด้วย Qt Quick (QML) + PySide6 วาดผ่าน Direct3D 11 (Qt RHI) ย่อ/คืนหน้าต่างได้ทันทีโดยไม่สร้าง UI ใหม่
- **ประหยัดทรัพยากรตอนย่อ:** หยุดตัวจับเวลาและการวาด UI ระหว่างย่อหรือซ่อนลง Tray งานเบื้องหลัง (Optimizer, TTS, Mobile Microphone) ยังทำงานตามปกติ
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
หากต้องการรันจาก Source Code (Python 3.9 ใน `.venv` ของโปรเจกต์):
```powershell
# ติดตั้ง Library ที่จำเป็น (รวม PySide6 6.10.3)
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# รันโปรแกรม (UI ใหม่ Qt Quick/QML)
.\.venv\Scripts\python.exe main.py

# ย้อนกลับไปใช้ UI เดิม (CustomTkinter) ชั่วคราว
.\.venv\Scripts\python.exe main.py --legacy-ui
```

ตัวเลือกเพิ่มเติมของ UI ใหม่:
- `--graphics=d3d11|warp|software|opengl|vulkan` หรือตัวแปร `STREAMER_SUITE_GRAPHICS` เลือก graphics backend (ค่าเริ่มต้น `auto` = Direct3D 11 → WARP → Software)
- หาก graphics เริ่มไม่ได้ ครั้งถัดไปจะใช้ Software renderer อัตโนมัติ (ลบ `%APPDATA%\TDitbam-Streamer-Suite\graphics_fallback.txt` เพื่อลอง Direct3D 11 อีกครั้ง)
- ตัวแปร `STREAMER_SUITE_UI=legacy` ใช้ UI เดิมได้เช่นกัน
- วัดประสิทธิภาพ UI: `.\.venv\Scripts\python.exe tools\bench_gui.py --ui qml --cycles 100` (ผลล่าสุดอยู่ใน `docs/performance/`)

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
- `gui/qt/`: UI ใหม่ (Python backend + `qml/` frontend)
- `gui/`: UI เดิม CustomTkinter (สำรองไว้ย้อนกลับชั่วคราว)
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
- **Runtime:** Qt 6 / PySide6 (LGPLv3), CustomTkinter (UI สำรอง), TikTokLive, edge-tts, deep-translator, pygame-ce, psutil, pystray, Pillow, gTTS และ pytchat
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
2. **Live Trim จาก CPU GHz** เลือกไฟล์ MSI Afterburner HML หรือ JSON แล้วกด Apply ใน Adaptive Stability หรือ Custom ความถี่ตั้งแต่ 95% ของเพดานต่อเนื่อง 3 รอบจะเพิ่ม 100 MHz ความถี่ไม่เกิน 75% ต่อเนื่อง 3 รอบจะลด 100 MHz เว้นอย่างน้อย 5 วินาทีต่อการปรับ พื้นขั้นต่ำ 3100 MHz (โปรไฟล์ที่เริ่มต่ำกว่านี้ใช้ค่าเริ่มต้นเป็นพื้น) เพิ่มได้ถึง Turbo ที่ยืนยันรายกลุ่ม โหมด Auto ประเมินแต่ละกลุ่มแยกกัน โดยใช้ความถี่สูงสุดของ logical CPU ในกลุ่ม

ไฟล์ต้องอยู่บนเครื่องเดียวกันและเขียนทับแบบ atomic จากผู้เก็บข้อมูลที่เชื่อถือได้ทุกประมาณ 2 วินาที แหล่งข้อมูลภายนอกเป็นส่วนที่ต้องจัดให้พร้อมก่อนใช้ live trim รุ่นนี้ ตัวอย่างโครงสร้างข้อมูลต่อช่วง

```json
{
  "timestamp": 0,
  "thermal_throttling": false,
  "power_limit_throttling": false,
  "cpu_clock_mhz": 3300,
  "logical_clocks_mhz": {"0": 3300, "1": 3300, "2": 2200, "3": 2200}
}
```

ใช้ Unix time ณ สิ้นช่วงเป็น `timestamp` และ logical CPU index แบบเริ่มที่ 0 ใน `logical_clocks_mhz` สำหรับ CPU Hybrid ต้องมีค่าครบของกลุ่มที่ควบคุม คอลัมน์ CPU1 clock ใน HML ตรงกับ index 0 เมื่อพบ CPU throttling จะสะสมรอบลดเพดาน และพักการเพิ่มเพดาน ข้อมูลซ้ำไม่เพิ่มรอบ ข้อมูลอายุเกิน 8 วินาทีจะหมดอายุ FPS ยังคงแสดงประกอบได้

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

- เปิด Log history to file ใน MSI Afterburner และเลือกไฟล์เดียวกันในช่อง **MSI Afterburner log (.hml)** กด Apply Settings เพื่อบันทึกพาธพร้อมเปิด Live Trim
- เปิดการตรวจวัด CPU temperature, CPU power, CPU usage และ CPU1 clock ถึง CPU N clock ให้ครบทุก logical processor แอปอ่านเฉพาะส่วนหัวและท้ายไฟล์ในขนาดจำกัด ไม่แก้ไขไฟล์ MSI
- หากไฟล์เต็มถึงขนาด Stop logging ที่ตั้งไว้ MSI จะหยุดบันทึก ให้เริ่มบันทึกใหม่โดยใช้การสร้างไฟล์ใหม่และคงขีดจำกัดขนาดไว้เพื่อไม่ให้ไฟล์โตไม่สิ้นสุด
- Effective Clock และ CPU throttling แสดงเฉพาะเมื่อมีคอลัมน์ CPU ที่ระบุชัดเจน ไม่แทนด้วย CPU Clock และไม่ใช้ GPU Temp limit/Power limit หากไม่มีข้อมูลจะแสดง “ไฟล์ MSI ไม่ได้ส่งค่านี้”
- หากไฟล์หายหรือหยุดอัปเดต เซนเซอร์จะไม่แสดงค่าค้างเป็นข้อมูลสด และ Live Trim จะพักจนกว่าจะมี clock ใหม่ การอ่าน JSON ยังมีไว้สำหรับเครื่องมือทดสอบจำลองภายใน ไม่ใช่แหล่งเซนเซอร์ของหน้าจอ
