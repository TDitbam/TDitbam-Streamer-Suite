# CPU Stability Engine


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
- หน้าจอแยกสเปก Turbo, เป้าหมายที่คำนวณ, เพดาน AC ที่อ่านกลับ และความถี่จริงที่ Windows วัดได้
- Frequency capping เป็นการตั้งเพดานผ่าน Windows ส่วนความถี่ขณะทำงานยังเปลี่ยนตามโหลดและข้อจำกัดฮาร์ดแวร์ ฟีเจอร์นี้ใช้เฉพาะการตั้งค่า AC ของ Windows และพร้อมใช้งานโดยไม่ต้องรีสตาร์ต ผลต่อ frametime ขึ้นอยู่กับเกม โหลด และเครื่อง

ข้อมูลอ้างอิง [Microsoft Windows Processor Power Management](https://learn.microsoft.com/en-us/windows-hardware/customize/power-settings/configure-processor-power-management-options), [Windows MaxFrequency](https://learn.microsoft.com/en-us/windows-hardware/customize/power-settings/options-for-perf-state-engine-maxfrequency), [Intel Core i5-13500HX](https://www.intel.com/content/www/us/en/products/sku/232156/intel-core-i513500hx-processor-24m-cache-up-to-4-70-ghz/specifications.html), [Intel Desktop 14th Gen](https://www.intel.com/content/www/us/en/products/docs/processors/core/core-14th-gen-desktop-brief.html) และ [AMD Ryzen 7 7800X3D](https://www.amd.com/en/products/processors/desktops/ryzen/7000-series/amd-ryzen-7-7800X3d.html)

## เปิด–ปิดการกำหนดคอร์รายเกม

ใน **Optimizer → Programs** หรือ **Supported Games** เลือก **Follow stability profile** (ค่าเริ่มต้น) เพื่อให้โปรไฟล์เลือกคอร์ เมื่อไม่มีโปรไฟล์กำหนดคอร์จะใช้กฎเกม เลือก **Use game core rule** เพื่อยึดกฎของเกมนั้นแม้โปรไฟล์เลือกทุกคอร์ หรือ **Affinity off** เพื่อปิดการกำหนดคอร์ของเกม การเปลี่ยนมีผลกับรอบถัดไปของ Optimizer และยังใช้ Process Priority ตามกฎเดิม เมื่อปิด ระบบจะคืน affinity เดิมหากค่าปัจจุบันยังตรงกับที่แอปเคยตั้งไว้

## Two-Stage Adaptive Ceiling

1. **Initial Stability Cap** ใช้ค่า Turbo ที่ยืนยันได้ คูณ 90% สำหรับโน้ตบุ๊กและเครื่องที่ระบุประเภทไม่ได้ หรือ 95% สำหรับเดสก์ท็อป แล้วปัดลงทีละ 100 MHz ด้วยจำนวนเต็ม เช่น E-Core Turbo 3,500 MHz บนโน้ตบุ๊กจะได้เพดาน 3,100 MHz
2. **Live Trim** เปิดสวิตช์ **Live Trim: ปรับเพดานตามความเร็ว CPU จริง** แล้วกดใช้การตั้งค่า ใน Adaptive Stability หรือ Custom โปรแกรมอ่านความถี่จาก Windows ทุก 2 วินาที เทียบกับค่ากลางของ 3 รอบก่อนหน้า ความถี่ตกตั้งแต่ 10% จะลดเพดาน 100 MHz แกว่งไม่เกิน 5% จะเพิ่ม 100 MHz แกว่งมากกว่านั้นจะไม่เพิ่ม และค่อยๆ ลดเข้าหาความถี่จริง + 100 MHz เว้นอย่างน้อย 5 วินาทีต่อการปรับ พื้นขั้นต่ำ 3100 MHz (โปรไฟล์ที่เริ่มต่ำกว่านี้ใช้ค่าเริ่มต้นเป็นพื้น) เพิ่มได้ถึง Turbo ที่ยืนยันรายกลุ่ม แต่ละกลุ่มคอร์ประเมินแยกกัน โดยใช้ความถี่สูงสุดของ logical CPU ในกลุ่ม

ผู้ที่เคยเลือกไฟล์ `.hml` ของ MSI Afterburner ไว้ในรุ่น 3.13.0 หรือเก่ากว่า จะได้สวิตช์นี้เปิดให้เอง ไม่ต้องเปิด Afterburner อีก

Windows Efficiency Class ใช้จัดกลุ่มคอร์ ส่วนเพดาน Turbo อ่านจากรายการสเปกผู้ผลิตในแอปเท่านั้น เครื่องที่รวม LP E-Core กับ E-Core หรือเครื่อง AMD Multi-CCD ที่ไม่มีเพดานยืนยันรายกลุ่มให้ใช้ Custom โดยเลือกค่าต่ำสุดที่ยืนยันได้ในกลุ่มที่ Windows ควบคุมร่วมกัน ทั้ง IPC, cache และ CCD topology ยังมีผลต่อการเลือกคอร์ [สเปก Intel Core Ultra 7 155H](https://www.intel.com/content/www/us/en/products/sku/236847/intel-core-ultra-7-processor-155h-24m-cache-up-to-4-80-ghz/specifications.html) · [Windows PowerDeterminePlatformRoleEx](https://learn.microsoft.com/en-us/windows/desktop/api/powerbase/nf-powerbase-powerdetermineplatformroleex)

## แผนทดสอบ A/B สำหรับ Frametime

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

## การอ่านค่า CPU

โปรแกรมอ่านจากตัวนับของ Windows (Performance Counters) โดยตรง ไม่ต้องติดตั้งหรือเปิดโปรแกรมอื่น และไม่ต้องใช้สิทธิ์ผู้ดูแล ค่าแสดงเมื่อเปิดแท็บ CPU Stability โดยไม่ต้องเปิด Live Trim

| ค่า | ตัวนับของ Windows |
| --- | --- |
| ความถี่รายเธรด | `% Processor Performance` × `Processor Frequency` |
| การใช้งาน CPU | `% Processor Utility` |
| กำลังไฟ CPU | `Energy Meter` เฉพาะเครื่องที่มี |

- ความถี่เป็นค่าเฉลี่ยระหว่างการอ่านสองครั้ง (1.5–2 วินาที) ตัวเลขจึงนิ่งกว่าและมักต่ำกว่า MSI Afterburner ซึ่งอ่านค่าขณะนั้น
- **ไม่มีอุณหภูมิ CPU** Windows ไม่มีค่าที่เชื่อถือได้ ค่า Thermal Zone มักค้างที่ตัวเลขเดียว ถ้าต้องการดูอุณหภูมิให้ใช้โปรแกรมอื่น
- ไม่มี FPS และสถานะ throttling ซึ่ง Live Trim ไม่ต้องใช้ เพราะดูจากความถี่ที่ตกลง
