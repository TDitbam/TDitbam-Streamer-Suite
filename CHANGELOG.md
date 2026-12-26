# บันทึกการเปลี่ยนแปลง (Changelog)

รุ่นใหม่อยู่ด้านบน

## v3.12.12 — บอทอ่านแชทไม่ช้าเมื่อเสียง Edge ล่ม

- **เมื่อเสียง Edge ที่เลือกไว้ไม่ตอบ บอทอ่านแชทใช้ gTTS ทันที 5 นาที** แล้วค่อยกลับไปลองเสียงเดิม จากเดิมที่รอเกือบ 7 วินาทีทุกข้อความ เสียงอื่นของ Edge ยังใช้ได้ตามปกติ
- อัปเดต edge-tts เป็น 7.4.3

## v3.12.11 — พิมพ์ข้อความเป็นเสียงในหน้าผู้ช่วย AI

- **หน้าผู้ช่วย AI มีแท็บย่อย**: คุยกับ AI และ **พิมพ์ข้อความเป็นเสียง**
- พิมพ์ข้อความแล้วกด **เจนเสียง** เลือกเสียง gTTS หรือ Edge ได้ (ไทยและอังกฤษ) เสียง Edge ปรับความเร็วได้ ไม่กระทบเสียงของบอทอ่านแชท
- เสียงที่เจนเก็บเป็นไฟล์ MP3 เล่นซ้ำได้โดยไม่ต้องใช้อินเทอร์เน็ต บันทึกเป็นไฟล์ไว้ที่อื่นได้ และเลือกให้เล่นเข้าไมค์ได้ (ต้องมี VB-CABLE)

## v3.12.10 — เตรียมเสียง System TTS ไว้ล่วงหน้า

- **เสียงแจ้งเตือน System TTS ถูกสร้างเก็บไว้ครบทุกประโยคล่วงหน้า** หลังเปิดโปรแกรมไม่กี่วินาที สร้างครั้งเดียวแล้วใช้ไฟล์เดิมตลอด จากเดิมที่ประโยคใหม่ต้องรอสร้างตอนแจ้งครั้งแรก การแจ้งเตือนจึงดังทันทีแม้ไม่มีอินเทอร์เน็ต
- สร้างเฉพาะระบบที่เปิดเสียงไว้และภาษาที่ใช้อยู่ ถ้าไม่มีอินเทอร์เน็ตจะลองใหม่ตอนเปิดโปรแกรมครั้งหน้า
- บอทอ่านแชทยังสร้างเสียงแบบเดิม

## v3.12.9 — แยกสวิตช์ System TTS ของแต่ละระบบ และคีย์ลัดบนคีย์บอร์ด

- **ทางลัดตั้งคีย์ลัดบนคีย์บอร์ดได้** เช่น Ctrl+Alt+1 หรือ F13 กดได้จากทุกโปรแกรมขณะเปิด Streamer Suite ไว้ รวมถึงตอนย่ออยู่ข้างนาฬิกา ถ้าคีย์ซ้ำกับทางลัดอื่นหรือโปรแกรมอื่นจะบอกให้รู้
- **แต่ละระบบเปิดปิดเสียงแจ้งเตือน System TTS แยกกันได้**: การเชื่อมต่อมือถือ (USB/Wi-Fi) ไมโครโฟนมือถือ แชร์หน้าจอ เสียงมือถือ และเว็บแคมมือถือ
- **เลือกให้เข้าไมค์แยกทีละระบบได้** เช่น ให้เพื่อนได้ยินเฉพาะตอนไมค์หลุด
- ปุ่ม System TTS ด้านบนของทุกหน้าเปิดแผงสวิตช์ของทุกระบบ มีปุ่มเปิดหรือปิดทั้งหมดด้วย
- แดชบอร์ด ทางลัด เมนูข้างนาฬิกา และผู้ช่วย AI สั่งทีละระบบได้ ทางลัดเดิมที่เคยสร้างไว้ยังใช้ได้และมีผลกับทุกระบบ
- ค่าเดิมย้ายมาให้เอง: ถ้าเคยปิดไว้ ทุกระบบจะเริ่มจากปิด
- เอาสวิตช์ "เสียงแจ้งเตือน (gTTS)" ในหน้าไมโครโฟนมือถือออก เพราะซ้ำกับปุ่มด้านบน

## v3.12.8 — เตือนความจำ ปุ่ม System TTS ทุกหน้า และแถบเมนูย่อได้

- **หน้าใหม่ เตือนความจำ**: ตั้งข้อความและเวลาได้สูงสุด 20 อัน แบบทุกวัน เฉพาะวันที่เลือก หรือครั้งเดียวตามวันที่ ถึงเวลาแล้วโปรแกรมพูดข้อความด้วยเสียง System TTS และแสดงการแจ้งเตือนของ Windows มีปุ่ม **ลองฟัง** ทุกรายการ
- **เตือนซ้ำได้**: เลือกให้ซ้ำทุก 1 นาทีถึง 2 ชั่วโมง นาน 5 นาทีถึง 24 ชั่วโมง กด **รับทราบ หยุดเตือน** ที่ด้านบนของทุกหน้าหรือเมนูข้างนาฬิกาเมื่อทำแล้ว
- **เตือนความจำมี System TTS ของตัวเอง**: เปิดปิดเสียงและเลือกให้เข้าไมค์แยกได้ การปิด System TTS จากปุ่ม ทางลัด หรือเมนูข้างนาฬิกาไม่ทำให้เตือนความจำเงียบ
- **ผู้ช่วย AI คุมโปรแกรมได้**: พิมพ์สั่ง เช่น "เตือนดื่มน้ำตอนบ่ายสาม" หรือ "เปิดไมค์มือถือผ่าน Wi-Fi" AI เลือกได้เฉพาะคำสั่งที่โปรแกรมกำหนดไว้ และทุกคำสั่งต้องกด **อนุญาต** ก่อน โดยมีคำเตือนบอกว่าจะเกิดอะไรขึ้น (ดูสถานะอย่างเดียวไม่ต้องถาม) เปิด **ข้ามการขออนุญาต** ได้ถ้าไม่อยากให้ถาม โปรแกรมจะเตือนก่อนเปิด และแสดงคำเตือนกับทุกคำสั่งที่ทำไป ต้องใช้โมเดลที่รองรับ tools เช่น qwen3.5:4b และปิดความสามารถนี้ได้
- **ล้าง RAM ที่ค้างทุก 1 ชั่วโมง** (ตัวปรับแต่งระบบ > ล้างไฟล์ขยะ): ล้าง standby list ด้วย RAMMap ถ้าวางไว้ในโฟลเดอร์โปรแกรม (`RAMMap\RAMMap64.exe`) และยอมรับ EULA แล้ว ไม่อย่างนั้นสั่ง Windows ล้างเองแบบเดียวกัน ทำงานผ่าน Windows Task Scheduler แม้กำลังเล่นเกมหรือปิดโปรแกรมอยู่ ปิดเปิดได้ (ค่าเริ่มต้นคือปิด) และมีปุ่มล้างทันที
- **แถบเมนูด้านซ้ายย่อเหลือแค่ไอคอนและขยายกลับได้** โปรแกรมจำไว้ให้ครั้งหน้า และทุกเมนูมีไอคอน
- **ปุ่มเปิดปิด System TTS อยู่ด้านบนของทุกหน้า** เป็นค่าเดียวกันทุกที่
- เตือนความจำทำงานขณะเปิดโปรแกรมไว้ รวมถึงตอนย่ออยู่ข้างนาฬิกา

## v3.12.7 — ล้างไฟล์ขยะอัตโนมัติผ่าน Task Scheduler

- **ล้างไฟล์ขยะอัตโนมัติทำงานผ่าน Task Scheduler ของ Windows** จึงล้างได้แม้ปิดโปรแกรมหรือไม่ได้เปิดตัวปรับแต่งระบบ (ต้องลงชื่อเข้าใช้ Windows อยู่) ทำงานเบื้องหลังไม่มีหน้าต่างเด้ง
- ตั้งได้ว่า **ทุกวัน เฉพาะวันที่เลือก** ตามเวลาที่ตั้ง หรือ **ทุก 1–12 ชั่วโมง** ถ้าคอมปิดอยู่ตอนถึงเวลา จะล้างหลังเปิดเครื่อง
- **ข้ามรอบถ้ากำลังเล่นเกม** ที่อยู่ในรายการเกมที่รองรับ (ปิดตัวเลือกนี้ได้)
- **แคชกราฟิก (NVIDIA, AMD, Intel) ล้างสัปดาห์ละครั้ง** ทั้งแบบอัตโนมัติและแบบกดเอง เกมจะได้ไม่ต้องสร้างแคชใหม่บ่อย ไฟล์ขยะอื่นล้างตามเวลาที่ตั้งเหมือนเดิม
- หน้าล้างไฟล์ขยะแสดงเวลาล้างครั้งถัดไปและผลของรอบล่าสุด
- เวลาล้างอัตโนมัติเดิมย้ายมาให้เองเมื่อเปิดโปรแกรมด้วยสิทธิ์ผู้ดูแล เฉพาะเครื่องที่เคยล้างอัตโนมัติจริง ผู้ใช้ใหม่เริ่มแบบปิดไว้
- ถอนการติดตั้งแล้วงานล้างอัตโนมัติใน Task Scheduler จะถูกลบด้วย

## v3.12.6 — บอทอ่านแชทไม่อ่านอิโมจิแล้ว และถอดเสียงที่ต้องใช้ API key

- **แก้บอทอ่านแชทอ่านชื่ออิโมจิของ YouTube** เมื่อผู้ชมส่งหลายตัวติดกันหรือพิมพ์ติดกับข้อความ เช่น `:face-red-heart-shape::face-red-heart-shape:` ตอนนี้อ่านเฉพาะข้อความที่พิมพ์
- ตัดอิโมจิแบบรูป (😂 ❤️ 🇹🇭) ออกก่อนอ่านทุกแพลตฟอร์ม และตัดอิโมจิของ TikTok ที่มาเป็นชื่อในวงเล็บ เช่น `[laughwithtears]`
- ไม่อ่านอิโมจิในชื่อผู้ชม ถ้าชื่อมีแต่อิโมจิจะเรียกว่า "ผู้ชม"
- ข้อความที่มีแต่อิโมจิจะถูกข้าม ส่วนเวลา ลิงก์ และตัวเลขยังอ่านตามปกติ
- อีโมตของ Twitch เช่น `Kappa` ยังถูกอ่าน เพราะส่งมาเป็นคำธรรมดา
- **ถอดเสียง Gemini API และ OpenAI API ออก** เหลือ Edge TTS และ gTTS ซึ่งไม่ต้องใช้ API key ใครที่เคยเลือกสองระบบนี้จะเปลี่ยนเป็น Edge TTS ให้เอง
- ลบ API key และค่าของสองระบบนี้ที่เคยบันทึกไว้ใน `config.ini` ให้เองเมื่อเปิดโปรแกรม
- **เปิดปิดเสียงแจ้งเตือน System TTS ได้จากหลายที่**: ตั้งค่าแอป ปุ่มบนแดชบอร์ด ทางลัด และเมนูคลิกขวาของไอคอนข้างนาฬิกา เดิมมีแค่ในหน้าไมโครโฟนมือถือ เป็นค่าเดียวกันทั้งหมดและบันทึกทันที บอทอ่านแชทไม่เกี่ยวด้วย

## v3.12.5 — System TTS เข้าไมค์ได้ และรวมล้างไฟล์ขยะเข้ากับตัวปรับแต่งระบบ

- **ตั้งค่า → System TTS**: เพิ่มสวิตช์ **ให้ System TTS เข้าไมค์** สำหรับเสียงแจ้งเตือนของไมโครโฟนมือถือ แชร์หน้าจอ เสียงมือถือ และเว็บแคมมือถือ เปิดแล้วเสียงแจ้งเตือนจะเข้า CABLE Input ด้วย โปรแกรมที่ใช้ CABLE Output เป็นไมค์ (Discord เกม OBS) จะได้ยิน ค่าเริ่มต้นคือปิด และบันทึกทันที
- เสียงแจ้งเตือนยังออกลำโพงเหมือนเดิมทั้งตอนเปิดและปิด ถ้าไม่มี VB-CABLE โปรแกรมจะแจ้งตอนเปิดสวิตช์ และแยกจากสวิตช์ของ Bot Live Chat ในหน้าเสียงพูดเข้าไมค์
- **ล้างไฟล์ขยะย้ายไปอยู่ในตัวปรับแต่งระบบ** เป็นแท็บ **ล้างไฟล์ขยะ** เมนูซ้ายจึงสั้นลง การตั้งเวลาล้างอัตโนมัติและค่าที่ตั้งไว้เหมือนเดิม
- **ตั้งเวลาปิดเครื่องได้หลายเวลา** (สูงสุด 20): แต่ละเวลาเลือกได้ว่าทุกวัน เฉพาะวันที่เลือก (จันทร์–อาทิตย์) หรือครั้งเดียวตามวันที่ เปิดปิด แก้ไข และลบแยกกัน แสดงเวลาปิดเครื่องครั้งถัดไป การเพิ่มและแก้ไขมีผลเมื่อกด **บันทึกและนำไปใช้** เท่านั้น เวลาเดิมที่เปิดไว้ย้ายมาให้เอง ใช้ได้กับโน้ตบุ๊กที่ใช้แบตเตอรี่ด้วย
- **เครื่องมือ Windows → สคริปต์**: รวมคำสั่ง **WinUtil** (Chris Titus Tech) และ **RemoveWindowsAI** (zoicware) มีปุ่มคัดลอกคำสั่งและเปิดเว็บไซต์ โปรแกรมไม่รันสคริปต์ให้ ต้องวางใน PowerShell เอง
- **เมนูคลิกขวาของไอคอนข้างนาฬิกา**: เริ่ม/หยุดบอทอ่านแชท ตัวปรับแต่งระบบ ไมโครโฟนมือถือ แชร์หน้าจอ เสียงมือถือ และเว็บแคมมือถือ ต่อไมค์ผ่าน USB หรือ Wi-Fi เปิดปิด System TTS เข้าไมค์ รันทางลัด ดูเวลาปิดเครื่องครั้งถัดไป และเปิดหน้าที่ต้องการได้เลย เมนูเป็นภาษาไทยทั้งหมดเมื่อใช้ภาษาไทย
- **ทางลัด → System TTS เข้าไมค์**: ปุ่มเปิดปิดบนแดชบอร์ดที่บอกสถานะ และเลือกเป็นคำสั่งของทางลัดที่สร้างเองได้
- **Bot Live Chat มีชื่อไทยว่า "บอทอ่านแชท"** ทุกหน้าเมื่อใช้ภาษาไทย (ภาษาอังกฤษใช้ชื่อเดิม)

## v3.12.4 — แยกแชร์จอกับเสียงมือถือเข้าคอม และปรับบัฟเฟอร์ Wi-Fi ได้ระหว่างใช้งาน

- **แชร์หน้าจอกับเสียงมือถือเข้าคอมแยกกันแล้ว**: มีปุ่มเริ่ม/หยุดและสถานะของตัวเอง เปิดเฉพาะภาพ เฉพาะเสียง หรือทั้งคู่ก็ได้ ปุ่ม **เริ่มแชร์หน้าจอ** จึงเปิดแค่ภาพ ถ้าต้องการเสียงให้กด **เริ่มเสียงมือถือ** ด้วย
- เสียงมือถือมีหน้าต่างเล็กชื่อ "TDitbam Phone Sound" ถ้าใช้ OBS จับเสียงแบบ Application Audio Capture ให้เลือกหน้าต่างนี้แทนหน้าต่างภาพเดิม
- **บัฟเฟอร์เสียงมือถือแยกค่า USB และ Wi-Fi** และเลือกได้ว่าจะใช้ค่าเดียวกับไมโครโฟนมือถือหรือแยกกัน เปลี่ยนแล้วมีผลทันทีโดยไม่ต้องกดหยุดก่อน (เสียงเงียบไปครู่หนึ่งตอนเริ่มใหม่)
- **แชร์หน้าจอตั้งบัฟเฟอร์ภาพได้** แยกค่า USB และ Wi-Fi (0–500 ms ค่าเริ่มต้น 0 = ไม่ใช้บัฟเฟอร์) ช่วยให้ภาพที่กระตุกลื่นขึ้นหรือปรับให้ตรงกับเสียง แต่ภาพจะช้าลงตามค่าที่ตั้ง เปลี่ยนระหว่างแชร์จอได้ หน้าต่างภาพจะเปิดใหม่ทันที
- **บัฟเฟอร์ Wi-Fi ของไมค์มีผลทันที**: ไมค์ที่ใช้ Wi-Fi อยู่จะเริ่มใหม่ด้วยค่าที่เลือก ไม่ต้องกดรีสตาร์ทไมค์เอง
- ทั้งสองระบบย้ายระหว่าง USB กับ Wi-Fi ตามมือถือเองเหมือนเดิม

## v3.12.3 — ไมค์มือถือและแชร์หน้าจอสลับ USB เป็น Wi-Fi ได้จริง และเลือกบัฟเฟอร์ USB ได้

- **แก้ดึงสาย USB แล้วไม่ย้ายไป Wi-Fi**: เดิมถ้าเริ่มไมค์หรือแชร์หน้าจอทันทีหลังต่อ USB (โดยเฉพาะหลังรีสตาร์ทมือถือ) Wi-Fi สำรองจะไม่ถูกเปิดเลยเพราะมือถือกำลังใช้งาน ตอนนี้โปรแกรมเปิด Wi-Fi สำรองให้เสร็จก่อนเริ่มไมค์ แชร์หน้าจอ หรือเว็บแคม การเริ่มครั้งแรกหลังรีสตาร์ทมือถือจึงช้าลงไม่กี่วินาที (ต้องเปิด "สลับไป Wi-Fi เมื่อ USB หลุด")
- โหมดตรวจหาอัตโนมัติและ USB ADB ลองต่อ Wi-Fi สำรองซ้ำเมื่อ USB หลุด ไม่หยุดหลังลองครั้งแรก
- แชร์หน้าจอโดยไม่เปิดไมค์ก็ตรวจพบสายหลุดภายในประมาณ 1 วินาที (เดิมนานถึง 10 วินาที)
- **เลือกบัฟเฟอร์ตอนใช้ USB ได้จากเมนู** (10–500 ms) ทั้งหน้าไมโครโฟนมือถือและแชร์หน้าจอ ใช้ค่าเดียวกัน ไมค์ที่ใช้ USB อยู่จะเริ่มใหม่ด้วยค่าที่เลือกทันที ส่วนแชร์หน้าจอใช้ค่าใหม่เมื่อเริ่มครั้งถัดไป

## v3.12.2 — แก้ช่องเลือกโปรแกรมในตัวปรับแต่งระบบ

- **ตัวปรับแต่งระบบ → เพิ่มแบบรวดเร็ว**: กดเลือกโปรแกรมจากรายการที่กำลังทำงานแล้วค่าค้างไว้ตามที่เลือก ไม่เด้งกลับไปรายการแรกอีก ปุ่ม **เพิ่มที่เลือก** จึงเพิ่มโปรแกรมที่เลือกจริง

## v3.12.1 — ปรับแดชบอร์ด: ตั้งค่าบอต ทางลัดไมค์มือถือ และทางลัดอะไรก็ได้

- **แดชบอร์ด → ตั้งค่า Bot Live Chat**: แก้แพลตฟอร์ม (YouTube / Twitch / TikTok) ช่อง/Video ID เสียงและผู้ให้บริการเสียง แปลอัตโนมัติ กรองคำ แล้วกด **บันทึก** ได้จากแดชบอร์ดเลย ค่าเดียวกับหน้า Bot Live Chat ซ่อนการ์ดได้ด้วยปุ่ม **ซ่อน**
- **แดชบอร์ด → ทางลัด**: ปุ่ม **ไมค์ USB** (ต่อมือถือผ่านสาย USB แล้วเปิดไมค์ให้ทันที) **ไมค์ Wi-Fi** (ต่อมือถือที่จำไว้ผ่าน Wi-Fi แล้วเปิดไมค์) และ **ปิดไมค์** พร้อมแสดงสถานะไมค์มือถือ ถ้าต่อ USB ไม่ได้ โปรแกรมจะไม่ไปเปิดไมค์ผ่าน Wi-Fi แทนเอง
- ทางลัดที่บันทึกไว้ทั้งหมดขึ้นเป็นปุ่มบนแดชบอร์ด มีปุ่ม **+ เพิ่มทางลัด** เปิดฟอร์มเพิ่มได้ทันทีโดยไม่ต้องไปหน้าทางลัด
- ทางลัดชนิดใหม่ **คำสั่งใน Streamer Suite**: ไมค์มือถือ (ต่อ USB / ต่อ Wi-Fi / ปิด) เริ่ม/หยุด Bot Live Chat และเริ่ม/หยุด Optimizer ใช้ได้จากหน้าต่างโปรแกรมเท่านั้น (สั่งผ่าน `--shortcut` ใน cmd ไม่ได้) ส่วนชนิดโปรแกรมเปิดได้ทั้งโปรแกรม ไฟล์ `.lnk` ไฟล์เอกสาร และโฟลเดอร์

## v3.12.0 — ผู้ช่วย AI ถามตอบในเครื่อง ตอบกลับเป็นเสียง

- เพิ่มแท็บใหม่ **ผู้ช่วย AI**: พิมพ์คำถามแล้ว AI ที่รันในเครื่องผ่าน [Ollama](https://ollama.com) จะตอบ คำตอบขึ้นบนจอทีละส่วน และ**อ่านออกเสียงที่ลำโพง**ด้วยเสียงที่เลือกไว้ในหน้า Bot Live Chat (Edge-TTS, gTTS, Gemini หรือ OpenAI)
- เริ่มพูดได้ก่อนที่ AI จะตอบเสร็จ เพราะโปรแกรมแบ่งคำตอบเป็นช่วงแล้วส่งไปอ่านทีละช่วง ตัดตัวจัดรูปแบบ (markdown) ลิงก์ และโค้ดออกก่อนอ่าน
- AI จำบทสนทนาก่อนหน้าได้ 12 ข้อความ มีปุ่ม **หยุด** (หยุดทั้งการตอบและเสียง) ปุ่ม **ล้าง** สวิตช์ **อ่านคำตอบออกเสียง** และเลือกโมเดลได้ (ค่าเริ่มต้น `qwen3.5:4b`) การตั้งค่าบันทึกทันที
- คำถามและคำตอบอยู่ในเครื่องทั้งหมด มีแค่ผู้ให้บริการเสียงที่เลือกไว้ที่ต้องใช้อินเทอร์เน็ต เสียงคำตอบออกที่ลำโพงเท่านั้น ไม่เข้าไมค์ (VB-CABLE)
- ต้องติดตั้ง Ollama และโหลดโมเดลก่อน ดู [docs/offline-ai-th.md](docs/offline-ai-th.md) การสร้างเสียงของ Edge-TTS และระบบอ่านแชทเดิมไม่เปลี่ยน

## v3.11.0 — แปลแชทแบบออฟไลน์ด้วย AI ในเครื่อง (Ollama)

- **Bot Live Chat → แปลอัตโนมัติ (ไทย)** เลือก **ตัวแปลภาษา** ได้แล้ว: Google Translate (ออนไลน์ ค่าเดิม) หรือ **Ollama (ออฟไลน์ ในเครื่องนี้)** ซึ่งใช้โมเดล AI ที่รันบนคอมเอง ใช้ได้โดยไม่ต้องต่ออินเทอร์เน็ต ข้อความแชทไม่ถูกส่งออกนอกเครื่อง และไม่ติดโควตาของ Google
- เลือกโมเดลจากรายการที่ติดตั้งใน Ollama มีปุ่ม **รีเฟรชโมเดล** และ **ทดสอบแปล** ที่แสดงผลแปลกับเวลาที่ใช้ แนะนำ `qwen3.5:4b` (บนเครื่องผู้พัฒนา RTX 4060 Laptop แปลประโยคแชทสั้นประมาณ 0.3 วินาที; `gemma4:12b` แปลภาษาพูดได้เป็นธรรมชาติกว่าแต่ใช้ 1–3 วินาที)
- ส่วนที่เป็นภาษาไทยในข้อความยังคงเดิมเหมือนการแปลแบบเดิม ถ้า Ollama ไม่ได้เปิดอยู่ บอตจะอ่านข้อความต้นฉบับและลองใหม่หลัง 30 วินาที โดยไม่ทำให้คิวค้าง
- ต้องติดตั้ง Ollama จาก [ollama.com](https://ollama.com) แล้วโหลดโมเดลด้วย `ollama pull qwen3.5:4b` ตัวติดตั้ง Streamer Suite ไม่ได้รวม Ollama หรือโมเดลมาด้วย ดู [docs/offline-ai-th.md](docs/offline-ai-th.md)
- การสร้างเสียง (Edge-TTS, gTTS, Gemini, OpenAI) ไม่เปลี่ยน

## v3.10.1 — แก้รายการคำกรองแชท

- ตัวอ่านเสียง หน้าจอ Qt และหน้าจอเดิมใช้รายการเดียวกัน รองรับทั้งจุลภาคและการขึ้นบรรทัดใหม่ ข้ามช่องว่างและคำซ้ำ
- ใช้ไฟล์ `%APPDATA%\TDitbam-Streamer-Suite\bad_words.txt` เป็นหลัก หากยังไม่มีจะอ่านจาก `resources\bad_words.txt` ในโฟลเดอร์ข้อมูลเดิม บันทึกลงตำแหน่งหลักโดยเก็บไฟล์เก่าไว้
- เมื่ออ่านรายการไม่ได้หรือบันทึกไม่สำเร็จ โปรแกรมแจ้งข้อผิดพลาดและไม่เริ่มบอตด้วยรายการที่ไม่ถูกต้อง
- เพิ่มเครื่องมือวัดบริการและการทดสอบจำลองคิวกับโปรไฟล์ ดู [เงื่อนไขการวัดและการจำลอง](docs/service-scenarios-th.md)

## v3.10.0 — ทางลัด และเสียง TTS เข้าไมค์ผ่าน VB-CABLE

### ทางลัด (Shortcuts)
- เพิ่มหน้าใหม่ **ทางลัด**: สร้างปุ่มเปิดเว็บไซต์ เปิดโปรแกรม (.exe, .lnk, ไฟล์, โฟลเดอร์ พร้อมอาร์กิวเมนต์และโฟลเดอร์ที่ใช้ทำงาน) หรือรันคำสั่งผ่าน cmd (เลือกได้ว่าจะแสดงหน้าต่างคำสั่งหรือรันแบบซ่อน)
- แก้ไข ลบ และเลื่อนลำดับปุ่มได้ ทางลัดบันทึกไว้ที่ `%APPDATA%\TDitbam-Streamer-Suite\shortcuts.json`
- **สั่งรันผ่าน cmd:** `StreamerSuite.exe --shortcut "ชื่อทางลัด"` รันทางลัดได้โดยไม่เปิดหน้าต่างโปรแกรม ไม่ขอ UAC และใช้ได้แม้ Streamer Suite เปิดอยู่ ส่วน `StreamerSuite.exe --list-shortcuts` แสดงรายการทั้งหมด ปุ่ม "คัดลอก cmd" คัดลอกคำสั่งให้

### เสียงพูดเข้าไมค์ (Voice to Mic)
- เพิ่มหน้าใหม่ **เสียงพูดเข้าไมค์** (Voice to Mic): เสียง TTS ถูกส่งเข้า "CABLE Input" โปรแกรมที่ใช้ "CABLE Output" เป็นไมค์ (Discord, เกม) จะได้ยินเสียงนี้ และเล่นพร้อมกับไมค์มือถือได้ เพราะ Windows ผสมเสียงให้
- **ส่งเสียงอ่านแชทเข้าไมค์ด้วย:** ข้อความที่ Bot Live Chat อ่าน ถูกส่งเข้าไมค์ด้วย ถ้าไม่พบ VB-CABLE จะเล่นที่ลำโพงตามเดิม
- **ช่องพิมพ์ข้อความ:** พิมพ์แล้วกด Enter หรือ พูด เพื่อพูดเข้าไมค์ด้วยเสียงที่เลือกไว้ในหน้า Bot Live Chat ใช้ได้แม้ไม่ได้เปิด Bot Live Chat มีปุ่ม Stop สำหรับหยุดเสียงที่กำลังพูดและล้างข้อความที่รอ
- **ให้ได้ยินที่ลำโพงด้วย:** เปิดไว้เป็นค่าเริ่มต้น ปิดได้ถ้าอยากให้เสียงเข้าไมค์อย่างเดียว สวิตช์ในหน้านี้บันทึกทันทีที่เปลี่ยน
- การสร้างเสียง (Edge-TTS, gTTS, Gemini, OpenAI) ไม่เปลี่ยน ส่วนการส่งเข้าไมค์ใช้ waveOut ของ Windows ไม่ต้องลงโปรแกรมเพิ่ม

## v3.9.1 — OBS ไม่จับเสียงไมค์มือถือซ้ำ

- แก้: ใช้ Application Audio Capture ใน OBS จับเสียง StreamerSuite.exe (เสียง TTS) แล้วได้เสียงไมค์มือถือติดมาด้วย เพราะ OBS จับเสียงของโปรแกรมลูกทั้งหมด และ scrcpy ที่ส่งเสียงไมค์เข้า "CABLE Input" เป็นโปรแกรมลูกของ Streamer Suite
- ตอนนี้ scrcpy ของไมค์มือถือและเสียงจาก Screen Share เปิดแยกออกจาก Streamer Suite (ใช้ Windows Explorer เป็นตัวเปิด) OBS จึงจับได้เฉพาะเสียง TTS ส่วนไมค์ยังเข้า CABLE Output ตามเดิม โปรแกรมยังอ่าน log และสั่งหยุด scrcpy ได้เหมือนเดิม
- ถ้าเปิดแบบแยกไม่ได้ จะกลับไปเปิดแบบเดิมเอง ไมค์ยังใช้ได้

## v3.9.0 — UI ใหม่ด้วย Qt Quick (QML) และขอสิทธิ์ admin เฉพาะตอนใช้

### UI ใหม่
- เปลี่ยน UI จาก CustomTkinter เป็น PySide6 + Qt Quick (QML) วาดผ่าน Direct3D 11 (Qt RHI) ถ้าการ์ดจอใช้ไม่ได้จะเปลี่ยนไปใช้ WARP หรือ Software renderer เอง
- ย่อและคืนหน้าต่างโดยไม่สร้าง UI ใหม่ หน้าที่เปิดแล้วถูกเก็บไว้ ระหว่างย่อหรือซ่อนลง Tray จะหยุดตัวจับเวลาและการวาด UI แต่ Optimizer, อ่านแชท และไมโครโฟนมือถือยังทำงานตามปกติ
- Dashboard อัปเดต CPU ทุก 250 ms, RAM และกราฟทุก 500 ms, รายชื่อโปรแกรมทุก 1 วินาที เฉพาะตอนเปิดหน้า Dashboard อยู่ การวัด GPU ไม่หน่วงการวัด CPU อีกต่อไป
- เพิ่มสวิตช์ "Interface animations" ใน App Settings สำหรับปิดแอนิเมชัน
- มุมซ้ายบนแสดงไอคอนโปรแกรม
- ฟีเจอร์ ไฟล์ตั้งค่า และตำแหน่ง AppData เหมือนเดิม UI เดิมยังเรียกใช้ได้ชั่วคราวด้วย `--legacy-ui`

### ตัวติดตั้ง
- ปิด Streamer Suite และ adb/scrcpy ในโฟลเดอร์โปรแกรมด้วย taskkill ก่อนติดตั้งทับหรือถอนการติดตั้ง (adb บางครั้งไม่ยอมปิดเอง)
- ลบโฟลเดอร์ `parts` ของรุ่นเก่าก่อนติดตั้ง ไม่ให้ไลบรารีเก่าปนกับรุ่นใหม่ การตั้งค่าใน `%APPDATA%` ไม่ถูกแตะ
- ตัวติดตั้งยังต้องรันด้วยสิทธิ์ admin เหมือนเดิม

### สิทธิ์ admin

- **ขอสิทธิ์ admin เฉพาะตอนใช้:** โปรแกรมเปิดแบบผู้ใช้ทั่วไป Bot Live Chat และฟีเจอร์มือถือใช้ได้โดยไม่ต้องกด UAC ส่วน Optimizer, CPU Stability และการเปิดพร้อม Windows จะถามก่อน แล้วเปิดโปรแกรมใหม่ด้วยสิทธิ์ admin
- เพิ่มตัวเลือก **เปิดด้วยสิทธิ์ผู้ดูแลระบบเสมอ** ใน App Settings และถ้าเปิด Auto Start Optimizer หรือ CPU Stability Auto Apply ไว้ โปรแกรมจะขอสิทธิ์ตั้งแต่ตอนเปิดเหมือนเดิม
- ถ้ากดไม่อนุญาตในหน้าต่าง UAC โปรแกรมจะทำงานต่อแบบผู้ใช้ทั่วไป ไม่ปิดตัวลงเหมือนก่อน
- เปิดโปรแกรมซ้ำจะเรียกหน้าต่างเดิมขึ้นมาได้ ไม่ว่าตัวที่เปิดอยู่จะมีสิทธิ์ admin หรือไม่
- ล้างไฟล์ขยะโดยไม่มีสิทธิ์ admin จะข้าม `C:\Windows\Temp` และบอกใน log
- error ที่เคยถูกซ่อนไว้ ตอนนี้บันทึกลง log พร้อม traceback เพื่อให้หาสาเหตุได้
- แยกไฟล์ใหญ่ (`controller.py`, `mobile_mic_frame.py`, `logic.py`) เป็นไฟล์ย่อยตามหน้าที่ ไม่เปลี่ยนการทำงาน
- README สั้นลง ย้ายบันทึกการเปลี่ยนแปลงมาไว้ที่ไฟล์นี้ และย้ายคู่มือ CPU Stability ไปที่ `docs/cpu-stability.md`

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

## v3.6.0–v3.6.8 — 30 กันยายน 2026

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


## v3.6.5

รุ่นนี้เน้นแก้ปัญหาระบบเสียงและเพิ่มความเสถียรของการอัปเดตรายชื่อเกม โดยไม่เปลี่ยนการตั้งค่า Optimizer ที่ผู้ใช้กำหนดเอง

### แก้ไข Bot Live Chat และระบบเสียง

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

### Update Game List

- เปลี่ยนแหล่งข้อมูลรายชื่อเกมเป็น `optimizer-config.ini` บน GitHub
- ระบบอ่านเฉพาะ section `[PopularGames]` และตรวจสอบ policy/ชื่อไฟล์ `.exe` ก่อนนำไปใช้
- รองรับเวอร์ชันรายการจาก `[Presets]` และแสดงข้อมูลผ่าน Supported Games ตามเดิม
- การกด **Update Game List** จะอัปเดตเฉพาะรายชื่อเกม ไม่เปลี่ยน Settings, Targets หรือ Paths ของผู้ใช้
- คง `popular-games-cache.json` เป็นรายการล่าสุดที่ตรวจสอบผ่าน สำหรับใช้งานเมื่อออฟไลน์หรือดาวน์โหลดไม่สำเร็จ

### Build และ Installer

- อัปเดต Application Version, File Version และ Product Version เป็น **3.6.5**
- ชื่อไฟล์ installer: `TDitbam-Streamer-Suite-Setup-v3.6.5.exe`
- Build แบบ PyInstaller one-folder: `StreamerSuite.exe` และโฟลเดอร์ `parts`
- Inno Setup สร้าง installer แบบไฟล์เดียว พร้อมไฟล์ SHA-256 สำหรับตรวจสอบความสมบูรณ์

### การตรวจสอบ

- ตรวจสอบการดาวน์โหลดและแปลงรายชื่อเกมจาก URL จริงสำเร็จ: 99 เกม
- ผ่านชุดทดสอบ Game List และ Translation Rate Limiter รวม 16 รายการ

---

Release draft prepared on: 14 พฤศจิกายน 2569
Project Owner: Tditbam
Development Assistance: OpenAI Codex

### CPU Stability Engine — v3.6.6 และ v3.6.7

- เพิ่มแท็บ CPU Stability ใน Optimizer พร้อมโปรไฟล์ Adaptive Stability, Maximum Performance และ Custom
- เพิ่มการตรวจ Efficiency Class, คำนวณเพดานจากสเปก Turbo ที่ตรวจสอบได้, บันทึกโปรไฟล์ และเลือกใช้โปรไฟล์เมื่อเปิดแอป
- เพิ่มการสำรอง อ่านกลับ และคืนค่า AC ตาม GUID ของแผนพลังงาน พร้อมติดตาม CPU และแผนพลังงานในหน้าจอ
- เชื่อมตัวเลือก affinity กับ Optimizer เดิมและคง priority ตามกฎของโปรเซส
- เพิ่มสวิตช์เปิด–ปิดการกำหนดคอร์รายเกมใน Programs และ Supported Games พร้อมบันทึกตามชื่อไฟล์ executable
- ปรับ Adaptive เป็นเพดานเริ่มต้นตามประเภทเครื่องในขั้น 100 MHz และเพิ่ม Live trim แบบ opt-in จาก telemetry ภายนอก พร้อม cooldown และ rollback
- เพิ่มสเปก Turbo สำหรับ Intel Core Ultra 7 155H ที่ตรวจได้สามคลาสและ AMD Ryzen 7 9700X พร้อมแผนทดสอบ frametime A/B แบบสี่รูปแบบ

### v3.6.8 — ลดดีเลย์ YouTube Live Chat

- ส่งข้อความสดเข้าคิว TTS ทันทีเมื่อได้รับชุดข้อมูล และใช้ช่วงรอที่ YouTube แจ้งสำหรับการดึงชุดถัดไป
- อ่านแชทย้อนหลังตามจังหวะเดิมและเก็บประวัติข้อความล่าสุดสำหรับกันซ้ำเมื่อเชื่อมต่อใหม่

### v3.6.9 — ลดการเขียน Log ลงดิสก์

- รวมรายการ log ใน RAM แล้วเขียนไฟล์เป็นชุดทุก 60 วินาทีเมื่อมีรายการค้าง โดยไม่ตั้งรอบเขียนตอนคิวว่าง
- แสดง log บนหน้าจอตามเดิมและบันทึกรายการค้างเมื่อปิดตามปกติ

### v3.6.10 — อ่านเซนเซอร์ CPU แยกจาก Live Trim

- เพิ่มการอ่านจาก LibreHardwareMonitor บน loopback และไฟล์ JSON แบบอ่านอย่างเดียว
- แสดงแหล่งเซนเซอร์และระบุเมื่อเชื่อมต่อไม่ได้หรือข้อมูลหมดอายุ

### v3.6.11 — กฎคอร์รายเกมและเซนเซอร์ HWiNFO

- เลือกตามโปรไฟล์ ใช้กฎคอร์ของเกม หรือปิด affinity แยกตาม executable ได้ และตรวจชื่อกฎกับ mask ใน Optimizer Log ได้
- เพิ่ม HWiNFO Shared Memory สำหรับค่าเซนเซอร์ CPU แบบอ่านอย่างเดียว รองรับการอ่านร่วมกับ LibreHardwareMonitor

### v3.6.12 — คืนค่า Windows ทั้งเครื่อง

ที่ **Optimizer → CPU Stability** กด **Restore Windows defaults** เพื่อคืนเพดานความถี่, Minimum/Maximum Processor State และ EPP ตามค่า AC ก่อนแอปปรับในทุก Power Plan ที่มีข้อมูลสำรอง ระบบอ่านค่ากลับจาก Windows ก่อนลบรายการสำรองของแต่ละแผน หากคืนบางแผนไม่ได้จะเก็บรายการนั้นไว้ให้ลองอีกครั้ง

ปุ่มนี้หยุด Live Trim ปิด Auto Apply on Startup และพักการกำหนดคอร์และ Priority ของ Optimizer ทุกเกม เมื่อมีค่าเดิมจากเซสชันนี้ แอปจะคืนค่าที่แอปยังเป็นผู้กำหนดอยู่ สำหรับเกมที่เปิดค้างมาจากรุ่นเก่า ให้เปิดเกมใหม่เพื่อรับค่าเริ่มต้นจาก Windows อีกครั้ง เปิด **Apply game core and priority rules** เมื่อต้องการใช้กฎเกมที่บันทึกไว้อีกครั้ง

## v3.6.4 (English)

### September 30, 2026 Update

- Bot Live Chat now announces a username only when the active speaker changes.
- Consecutive messages from the same user are spoken without repeating their name.
- Returning to a previous user after another person speaks announces that username again.
- Added a real-time **Speaker Change Delay** setting from 0–10 seconds, defaulting to 0.75 seconds.
- The first message and consecutive messages from the same user do not receive the speaker-change pause.
- Stopping Bot Live Chat cancels an active pause immediately and resets speaker tracking.
- Emoji shortcodes such as `:smile:` are removed before text is sent to TTS; emoji-only messages are skipped entirely.

- Redesigned the complete desktop GUI around one shared design system for consistent colors, typography, cards, controls, and spacing.
- Added active-page navigation styling and responsive layouts across Dashboard, Bot Live Chat, Optimizer, Cleanup, Windows Tools, and Settings.
- Reordered common workflows so primary actions appear before managed lists and results, reducing visual clutter and unnecessary scrolling.
- Removed startup/tray white flashes by keeping the native window transparent until its dark first frame is fully rendered.
- Restoring from the taskbar or system tray now reuses the visible widget tree instead of blanking and repainting the entire UI on every activation.
- Lazily constructs secondary pages, reducing measured GUI startup from about 893ms to 188–245ms.
- Dashboard process text now refreshes atomically, while Quick Add skips unchanged process-list redraws and preserves selection.
- Added an OS-level **Single Instance** guard. Duplicate launches are rejected before GUI, audio, collectors, tray icons, or log handlers initialize.
- Added **Auto Start Optimizer** so the optimization service can start automatically after the app UI is ready.
- Fixed Optimizer policy isolation so only explicitly managed programs/directories receive affinity or priority changes; Windows shell processes such as Explorer and DWM are left untouched.
- Split machine-local `optimizer_config.ini` from the remote `popular-games.json` catalog so game-list updates never replace user settings, targets, or paths.
- Added a validated atomic `popular-games-cache.json` last-known-good fallback, plus migration from legacy embedded `PopularGames` sections.
- Reset Config now resets only local Optimizer preferences; Update Game List refreshes only the remote catalog.
- Separated the two startup settings: **Start Minimized** no longer rewrites Task Scheduler, and the startup task is updated only when **Run on Windows Startup** actually changes.
- Added 97 curated popular-game executable presets spanning major Steam, Epic, Riot, Battle.net, and online titles.
- Popular presets are stored separately from custom targets, keeping the Optimizer UI compact while user-defined policies continue to override presets.
- Added a searchable **Supported Games** tab showing display names, executables, policies, catalog version, source, and last update time.
- Added a one-time, non-destructive config migration and atomic `optimizer_config.ini` writes.
- Added a background update checker that reads stable semantic versions from the repository's public GitHub tags.
- Settings now shows the current app version, latest GitHub tag, update status, an Auto Check switch, and explicit Check/Open Release actions.
- Update checks never download or install files automatically.
- A duplicate launch now restores the existing window from the system tray instead of displaying an already-running dialog.
- Added optional native Windows notifications using the project-level `icon.ico`.
- Dashboard now has separate **Performance** and **Logs** tabs, keeping operational logs available without crowding the primary view.
- Performance reports P-Core/E-Core, RAM, GPU, and the top programs by CPU/RAM/GPU usage in real time.
- The Logs area is further split into All Logs, Bot Live Chat, and Optimizer tabs.
- Redesigned WinGet Manager with a compact action layout, command status, Enter shortcuts, and duplicate-command protection.
- The v3.6.4 application uses PyInstaller one-folder mode, keeping `StreamerSuite.exe` separate from its support files under `parts/`.
- Inno Setup produces one versioned Setup EXE and a matching SHA-256 checksum file; no BIN parts are required.
- The release script now relaunches itself through the Windows UAC prompt when Administrator permission is required and preserves the `-SkipInstaller` option.
- Optimizer targets can be selected from running processes in Quick Add; the original text/file workflow remains isolated under Manual Entry.
- Improved UI responsiveness by moving CPU/RAM/GPU sampling and process discovery off the Tk thread, caching CPU topology, and batching UI/log rendering.
- Quick Add now filters running processes while typing and refreshes its process cache automatically every five seconds.

#### Bot Live Chat

- Renamed Chat-TTS to **Bot Live Chat** across the UI and documentation.
- Added strict per-session cancellation, isolated message/audio queues, bounded worker shutdown, and exclusive audio-player ownership.
- Stale network collectors can no longer inject messages or audio into a newly started session.
- Session numbers now count actual starts sequentially.

#### Voice Providers

- Added selectable providers: **Edge TTS**, **gTTS**, **Gemini API Voice**, and **OpenAI API Voice**.
- Gemini supports selectable TTS models, voices, API key, and natural-language voice style.
- OpenAI supports selectable speech models, built-in voices, speed, API key, and voice instructions where supported.
- Gemini and OpenAI integrations are marked **Experimental**.
- API keys may be supplied through the UI or the `GEMINI_API_KEY` / `OPENAI_API_KEY` environment variables.

#### UI and Localization

- Added immediate Thai / English (US) UI switching with persistent language preference.
- Voice settings now show only fields belonging to the selected provider.
- Fixed duplicate paste when pressing `Ctrl+V`.

---

### 🌟 What's New
#### 🧰 Windows Tools Tab
We've added a dedicated **Windows Tools** tab to the primary sidebar. This section centralizes system-level utilities for easier access.

#### ⏰ Advanced Auto-Shutdown Scheduler
Never worry about leaving your PC on. You can now schedule a daily shutdown directly from the app.
- **Precision:** Uses native **Windows Task Scheduler**.
- **Reliability:** The task persists even if the application is closed.
- **Safety:** Includes a 60-second warning before shutdown.

#### ⚙️ E-CORE Support for Managed Directories
In the Optimizer, you can now set specific directories to run with **E-CORE** priority. This is perfect for managing background tasks or folders with low-priority processes.

---

### 🛠️ Bug Fixes & Stability
#### 🎙️ Bot Live Chat Robustness
Fixed the frequent "Voice Model Error".
- **Retry Mechanism:** Automatically retries up to 3 times with exponential backoff.
- **Stable Fallback:** Seamlessly switches to **gTTS (Google TTS)** if Edge-TTS remains unavailable.
- **Thread-Safe:** Fallback generation now runs in a separate thread to prevent UI freezing.

#### 🧩 Module Import & Path Fixes
Resolved the `ModuleNotFoundError` by implementing a robust **Auto-Path Correction** system. The application now correctly identifies its root directory regardless of how or where it is launched.

---

### 📂 UI/UX Enhancements
- **Restructured Navigation:** Promoted Windows Tools to a top-level menu item for better visibility.
- **Contextual Information:** Added info boxes across new features to guide users on their functionality.

---

### 📦 Deployment & Installation
- **Inno Setup (v3.4.0):** Updated installer script to handle new file structures and automatically create essential directories (`logs`, `msg_queue`, `temp_audio`).
- **Admin Privilege Handling:** Refined elevation requests to ensure system-level tools (Task Scheduler/Optimizer) function correctly.

---

**Release draft prepared on:** September 30, 2026
**Project Owner:** Tditbam

**Development Assistance:** Gemini CLI & OpenAI Codex

**Full Credits:** See [CREDITS.md](./CREDITS.md)

## บันทึกรุ่นเก่า

```text
==================================================
    อัปเดตระบบล่าสุด / Latest System Update
    วันที่ / Date: 30 กันยายน 2026 / September 30, 2026
==================================================

[Bot Live Chat]
- อ่านชื่อผู้ใช้เฉพาะเมื่อผู้พูดเปลี่ยน และข้ามชื่อเมื่อคนเดิมส่งข้อความต่อเนื่อง
- เมื่อกลับมาที่ผู้ใช้คนเดิมหลังมีคนอื่นแทรก ระบบจะอ่านชื่ออีกครั้ง
- เพิ่มค่าหน่วงเมื่อเปลี่ยนผู้พูด 0-10 วินาที ปรับได้แบบเรียลไทม์ และมีค่าเริ่มต้น 0.75 วินาที
- ข้าม shortcode อิโมจิรูปแบบ :อิโมจิ: ก่อนเข้า TTS และไม่สร้างเสียงสำหรับข้อความที่มีแต่อิโมจิ
- ปรับ GUI ทั้งโปรแกรมด้วย design system กลาง ให้สี ระยะห่าง card ปุ่ม และตัวอักษรเป็นชุดเดียวกัน
- ปรับ Sidebar ให้แสดงหน้าที่กำลังเลือก และทำ layout ทุกหน้าให้ responsive ที่ขนาดขั้นต่ำ 1000x700
- จัดหน้า Bot Live Chat, Optimizer, Cleanup, Windows Tools และ Settings ใหม่ให้ลำดับใช้งานชัดและไม่รก
- แก้สีขาวกระพริบตอนเปิด/restore โดยรอให้ dark frame วาดเสร็จก่อนแสดงหน้าต่าง
- แก้ UI รีเฟรชซ้ำเมื่อเปิดกลับจาก taskbar/System Tray โดยไม่ซ่อนและวาด widget ทั้งหมดใหม่ทุกครั้ง
- สร้างหน้ารองเมื่อเปิดครั้งแรก ลด startup GUI จากประมาณ 893ms เหลือ 188-245ms
- Dashboard อัปเดตตารางแบบ atomic และ Quick Add ไม่ redraw/reset ค่าเมื่อโปรเซสไม่เปลี่ยน
- เพิ่ม Single Instance ป้องกันการเปิดโปรแกรมซ้ำและการสร้างระบบเสียง/ตัวเก็บแชทซ้อนกัน
- เพิ่ม Auto Start Optimizer ใน App Settings เพื่อเริ่มระบบปรับแต่งอัตโนมัติหลังเปิดโปรแกรม
- เพิ่มแท็บ Supported Games พร้อมช่องค้นหา ชื่อเกม ไฟล์โปรแกรม Policy เวอร์ชัน แหล่งข้อมูล และเวลาอัปเดต
- แก้ Optimizer ให้ปรับเฉพาะโปรแกรม/โฟลเดอร์ที่ผู้ใช้เพิ่ม ไม่แตะ explorer.exe, dwm.exe และโปรเซสระบบที่ไม่ได้กำหนด
- แยก optimizer_config.ini ของผู้ใช้ออกจาก popular-games.json บน GitHub พร้อม popular-games-cache.json สำหรับรายการล่าสุดที่ตรวจสอบผ่าน
- Reset Config รีเซ็ตเฉพาะค่าของผู้ใช้ และ Update Game List อัปเดตเฉพาะรายชื่อเกมโดยไม่แตะ Settings, Targets หรือ Paths
- แยกการทำงาน Start Minimized ออกจาก Run on Windows Startup โดย Task Scheduler จะเปลี่ยนเฉพาะเมื่อสวิตช์ Startup เปลี่ยนจริง
- เพิ่ม preset โปรเซสเกมยอดนิยม 97 รายการ พร้อมรองรับเกมจาก Steam, Epic, Riot, Battle.net และเกมออนไลน์หลัก
- แยก PopularGames ออกจาก Custom Targets เพื่อให้ UI ไม่รก และค่า Custom ของผู้ใช้มีสิทธิ์สูงกว่า preset เสมอ
- เพิ่ม migration config แบบครั้งเดียวโดยไม่เขียนทับค่าเดิม และบันทึก optimizer_config.ini แบบ atomic
- เพิ่มระบบเช็กอัปเดตอัตโนมัติจาก GitHub Tag แบบ background ไม่ทำให้ UI ค้าง
- หน้า Settings แสดง Current Version, Latest GitHub Tag, สถานะอัปเดต, สวิตช์ Auto Check และปุ่มเปิดหน้า Release
- ระบบตรวจสอบเท่านั้น ไม่ดาวน์โหลดหรือติดตั้งไฟล์เอง
- เมื่อเปิดโปรแกรมซ้ำ ระบบจะเรียกหน้าต่างเดิมขึ้นจาก Tray โดยไม่สร้าง instance ใหม่
- เพิ่มการแจ้งเตือน Windows โดยใช้ icon.ico ของโปรเจกต์ และมีสวิตช์เปิด/ปิดใน App Settings
- Dashboard แยกแท็บ Performance และ Logs เพื่อไม่ให้ Log เบียดข้อมูลสำคัญ
- Performance แสดง P-Core/E-Core, RAM, GPU และโปรแกรมที่ใช้ CPU/RAM/GPU สูงสุดแบบเรียลไทม์
- Logs ยังอยู่ใน Dashboard และแยกย่อยเป็น All Logs, Bot Live Chat และ Optimizer
- ปรับ WinGet Manager ใหม่ให้กระชับ แสดงสถานะคำสั่ง รองรับกด Enter และล็อกปุ่มระหว่างทำงาน
- Build โปรแกรมแบบแยกไฟล์: `StreamerSuite.exe` อยู่หน้าสุด และไฟล์ประกอบอยู่ในโฟลเดอร์ `parts`
- Installer v3.6.4 เป็น Setup EXE ไฟล์เดียว พร้อมไฟล์ SHA-256 และไม่มี BIN Part
- build_release.ps1 ตรวจสิทธิ์และเปิด UAC เพื่อรันใหม่แบบ Administrator อัตโนมัติ พร้อมส่งต่อ -SkipInstaller
- เพิ่ม Quick Add สำหรับเลือกโปรเซสที่กำลังรัน และแยก Manual Entry สำหรับพิมพ์ชื่อหรือเลือกไฟล์ .exe
- แก้ UI อืดด้วย background CPU/RAM/GPU/process monitoring, topology cache และ batch UI/log rendering
- Quick Add เพิ่มช่องค้นหาแบบพิมพ์แล้วกรองทันที พร้อมรีเฟรชโปรเซสอัตโนมัติทุก 5 วินาที
- เปลี่ยนชื่อ Chat-TTS เป็น Bot Live Chat
- แยก Session, message queue และ audio queue ออกจากกันทุกครั้งที่ Start
- Stop จะส่ง cancellation signal, หยุดเสียง, ล้าง queue/ไฟล์ชั่วคราว และกัก worker เก่าจาก session ใหม่
- ป้องกันเสียงและข้อความจาก session เก่ากลับมาเล่นซ้อน
- เลข Session เพิ่มเฉพาะตอน Start: 1, 2, 3, ...

[Voice Providers]
- Edge TTS: เลือกเสียงภาษาไทย Premwadee/Niwat
- gTTS: เลือกภาษาไทยหรืออังกฤษ
- Gemini API Voice (Experimental): เลือก model, voice, style และ API key
- OpenAI API Voice (Experimental): เลือก model, voice, style, speed และ API key
- รองรับ environment variables: GEMINI_API_KEY และ OPENAI_API_KEY
- หมายเหตุ: API key ที่กรอกใน UI จะถูกบันทึกใน config.ini แบบข้อความปกติ

[Language & UI]
- เพิ่มภาษาไทยและ English (US) เปลี่ยนได้ทันทีจาก App Settings
- บันทึกภาษาที่เลือกไว้ใน config.ini
- หน้า Voice Settings แสดงเฉพาะข้อมูลของ provider ที่เลือก ลดความรกของ UI
- แก้ Ctrl+V วางข้อความซ้ำ

==================================================
    TDitbam Streamer Suite - Release Notes v3.6.4
==================================================

[ฟีเจอร์ใหม่ / New Features]
- **🧰 Windows Tools Tab:** เพิ่มเมนูหลักใหม่ใน Sidebar สำหรับจัดการเครื่องมือระบบ Windows โดยเฉพาะ
- **⏰ ระบบตั้งเวลาปิดเครื่อง (Auto-Shutdown):** สามารถตั้งเวลาปิดเครื่องรายวัน (HH:mm) ได้จากในโปรแกรม โดยใช้ระบบ Windows Task Scheduler เพื่อความแม่นยำสูงสุด แม้จะปิดโปรแกรมไปแล้วระบบยังทำงานต่อ
- **⚙️ E-CORE Support for Directories:** เพิ่มตัวเลือกให้สามารถกำหนดลำดับความสำคัญ (Priority) ของ Managed Directories เป็น E-CORE เพื่อการจัดการทรัพยากรที่ยืดหยุ่นขึ้นในหน้า Optimizer

[การแก้ไขบัคและเสถียรภาพ / Bug Fixes & Stability]
- **🎙️ Bot Live Chat Robustness:** แก้ไขปัญหา Voice Model Error บ่อยผิดปกติ โดยการเพิ่มระบบ Retry (ลองใหม่ 3 ครั้ง) พร้อมระบบสลับไปใช้ gTTS Fallback แบบอัตโนมัติเมื่อเกิดปัญหาเครือข่าย
- **🧩 Module Import Fix:** แก้ไขปัญหา `ModuleNotFoundError` ด้วยระบบ Auto-Path Correction ทำให้โปรแกรมสามารถรันได้ทุกที่อย่างเสถียร
- **🧵 Thread-Safe Operations:** ปรับปรุงการทำงานของเสียงสำรอง (gTTS) ให้ทำงานบน Thread แยก เพื่อป้องกันโปรแกรมค้าง (GUI Freezing)

[การปรับปรุง UI/UX / Interface Enhancements]
- **📂 Navigation Restructure:** ปรับปรุงโครงสร้างเมนูหลักใหม่ ย้าย Windows Tools ออกมาเป็นเมนูระดับบนเพื่อให้เข้าถึงง่ายขึ้น
- **📋 Information Boxes:** เพิ่มกล่องข้อมูลอธิบายการทำงานของฟีเจอร์ต่างๆ เพื่อให้ผู้ใช้เข้าใจระบบได้ดีขึ้น

[การติดตั้งและแจกจ่าย / Deployment]
- **📦 Inno Setup Update (v3.6.4):** กำหนดชื่อไฟล์ Setup จากเลขเวอร์ชัน และล้างเฉพาะไฟล์ของรุ่นที่กำลัง build โดยไม่ลบ release รุ่นเก่า
- **🛡️ Admin Privilege Handling:** ปรับปรุงการขอสิทธิ์ผู้ดูแลระบบเพื่อให้ฟีเจอร์ Windows Tools ทำงานได้สมบูรณ์

--------------------------------------------------
Release draft prepared on: 30 กันยายน 2569
Project Owner: Tditbam
Development Assistance: Gemini CLI & OpenAI Codex
Full Credits: CREDITS.md
--------------------------------------------------
```
