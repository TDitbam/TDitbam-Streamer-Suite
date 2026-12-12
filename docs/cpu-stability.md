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
- หน้าจอแยกสเปก Turbo, เป้าหมายที่คำนวณ, เพดาน AC ที่อ่านกลับ และค่าประมาณความถี่ขณะทำงานของ Windows ช่อง Effective Clock, อุณหภูมิ, กำลังไฟ และ throttling แสดง N/A เมื่อไม่มีข้อมูลจากผู้เก็บ telemetry
- Frequency capping เป็นการตั้งเพดานผ่าน Windows ส่วนความถี่ขณะทำงานยังเปลี่ยนตามโหลดและข้อจำกัดฮาร์ดแวร์ ฟีเจอร์นี้ใช้เฉพาะการตั้งค่า AC ของ Windows และพร้อมใช้งานโดยไม่ต้องรีสตาร์ต ผลต่อ frametime ขึ้นอยู่กับเกม โหลด และเครื่อง

ข้อมูลอ้างอิง [Microsoft Windows Processor Power Management](https://learn.microsoft.com/en-us/windows-hardware/customize/power-settings/configure-processor-power-management-options), [Windows MaxFrequency](https://learn.microsoft.com/en-us/windows-hardware/customize/power-settings/options-for-perf-state-engine-maxfrequency), [Intel Core i5-13500HX](https://www.intel.com/content/www/us/en/products/sku/232156/intel-core-i513500hx-processor-24m-cache-up-to-4-70-ghz/specifications.html), [Intel Desktop 14th Gen](https://www.intel.com/content/www/us/en/products/docs/processors/core/core-14th-gen-desktop-brief.html) และ [AMD Ryzen 7 7800X3D](https://www.amd.com/en/products/processors/desktops/ryzen/7000-series/amd-ryzen-7-7800X3d.html)

## เปิด–ปิดการกำหนดคอร์รายเกม

ใน **Optimizer → Programs** หรือ **Supported Games** เลือก **Follow stability profile** (ค่าเริ่มต้น) เพื่อให้โปรไฟล์เลือกคอร์ เมื่อไม่มีโปรไฟล์กำหนดคอร์จะใช้กฎเกม เลือก **Use game core rule** เพื่อยึดกฎของเกมนั้นแม้โปรไฟล์เลือกทุกคอร์ หรือ **Affinity off** เพื่อปิดการกำหนดคอร์ของเกม การเปลี่ยนมีผลกับรอบถัดไปของ Optimizer และยังใช้ Process Priority ตามกฎเดิม เมื่อปิด ระบบจะคืน affinity เดิมหากค่าปัจจุบันยังตรงกับที่แอปเคยตั้งไว้

## Two-Stage Adaptive Ceiling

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

## การอ่านค่าเซนเซอร์ CPU

ช่อง **Sensor source** แสดงว่าแอปอ่านค่าจากที่ใด การอ่านเซนเซอร์ทำงานเมื่อเปิดแท็บ CPU Stability และไม่ต้องกด Apply หรือเปิด Live Trim

- เปิด Log history to file ใน MSI Afterburner และเลือกไฟล์เดียวกันในช่อง **MSI Afterburner log (.hml)** กด Apply Settings เพื่อบันทึกพาธพร้อมเปิด Live Trim
- เปิดการตรวจวัด CPU temperature, CPU power, CPU usage และ CPU1 clock ถึง CPU N clock ให้ครบทุก logical processor แอปอ่านเฉพาะส่วนหัวและท้ายไฟล์ในขนาดจำกัด ไม่แก้ไขไฟล์ MSI
- หากไฟล์เต็มถึงขนาด Stop logging ที่ตั้งไว้ MSI จะหยุดบันทึก ให้เริ่มบันทึกใหม่โดยใช้การสร้างไฟล์ใหม่และคงขีดจำกัดขนาดไว้เพื่อไม่ให้ไฟล์โตไม่สิ้นสุด
- Effective Clock และ CPU throttling แสดงเฉพาะเมื่อมีคอลัมน์ CPU ที่ระบุชัดเจน ไม่แทนด้วย CPU Clock และไม่ใช้ GPU Temp limit/Power limit หากไม่มีข้อมูลจะแสดง “ไฟล์ MSI ไม่ได้ส่งค่านี้”
- หากไฟล์หายหรือหยุดอัปเดต เซนเซอร์จะไม่แสดงค่าค้างเป็นข้อมูลสด และ Live Trim จะพักจนกว่าจะมี clock ใหม่ การอ่าน JSON ยังมีไว้สำหรับเครื่องมือทดสอบจำลองภายใน ไม่ใช่แหล่งเซนเซอร์ของหน้าจอ
