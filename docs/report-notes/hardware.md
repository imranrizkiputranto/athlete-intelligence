# Report notes: hardware and mounting

*Hardware/CAD thread (Claude, Cowork), 17 Nov 2026; rewritten 25 Nov by the main thread for the three-phone design. Read with the full files in section 5; this summary is an index, not a substitute.*

## 1. Scope and status (25 Nov)

- **Current hardware: three phones, no custom electronics (Imran, 23 Nov).** Two **iPhone 16 Pro** (borrowed, uncased; the same model on both feet so left vs right is not a device difference) in **running armbands laced in** under the laces; Sensor Logger at about 100 Hz. An **iPhone 13** in the right thigh pocket records the **COROS** heart-rate arm strap (about 1 Hz) through Sensor Logger. Three jumps at start and end align all three phones.
- **ESP32-C6 pods: future work.** Pod 1 passed bench tests (8 Nov); enclosure v4.2 printed and test-fitted (16 to 17 Nov); soldering onto perfboard failed 19 Nov, so the pods were not finished. Their parts and decisions are kept in section 3 for the report's design history and future-work section.
- **Thread status:** Hardware/CAD thread inactive; the main thread (Cowork) owns these notes.

## 2. Phones and mounting

| Item | Detail | Source |
| :--- | :--- | :--- |
| Foot phones | iPhone 16 Pro × 2, uncased; published size 149.6 × 71.5 × 8.3 mm, 199 g | Vodafone spec page (19 Nov); the Report thread also read Apple's tech specs (23 Nov) |
| Sampling | About 100 Hz (Core Motion cap; streams 100.09 and 99.85 Hz on 22 Nov) | Apple DTS forum reply read by the Report thread; repo `docs/worklog.md` 22 Nov |
| Heart rate | COROS arm strap paired to an iPhone 13 (Sensor Logger), phone in the right thigh pocket | Project log Decisions 13 and 23 Nov |
| Mount | Running armband per foot, **laced in** under the laces, same position every run | Imran, 25 Nov |
| Why laced in | 24 Nov run without lacing: phones slipped up to 25° (right) and 34° (left), 5 stops to re-strap; 22 Nov laced-in run stayed within 2 to 5° for 30 min | Repo `docs/worklog.md` 24 Nov |
| Fallback | iPhone 13 plus one 16 Pro, swapped between feet each run, if both 16 Pros are not available | HANDOVER, 19 Nov |

**Mount decision history:** armband vs 3D-printed cradle was open from 19 Nov. Codex modelled an open-face PLA cradle v1 with soft straps and a fit coupon (19 Nov), then three fit variants PRINT A, B and C (0.2, 0.4 and 0.8 mm clearance per side plus 0.6 mm liner allowance; cavities 73.05 × 151.21, 73.45 × 151.61 and 74.25 × 152.41 mm) in the Fusion document "iphone 16 pod" (20 Nov). Not used: Imran chose armbands laced in (25 Nov); a rigid PLA cradle needs an accurate fit and risks marking borrowed phones.

**Limitations to state:** about 199 g on each foot may change gait (needs a source before any claim); 100 Hz limits contact-time precision (Young 2022 Table 3 p.7 at 60 Hz; Apte 2021 p.11 recommends ≥ 500 Hz); armband model and size not recorded (Imran to add).

## 3. Future work: the ESP32 pods

### 3a. Pod parts (two pods: left and right)

| Part | Detail | Source |
| :--- | :--- | :--- |
| Microcontroller | Adafruit ESP32-C6 Feather (ADA5933): Wi-Fi, JST-PH battery port, MAX17048 fuel gauge (0x36), STEMMA QT, NeoPixel, deep sleep "as low as 17uA" (Pimoroni description) | Project log, "Hardware and bill of materials" |
| IMU | Adafruit LSM6DSOX 6-axis (0x6A), on the STEMMA QT cable (50 mm JST-SH) | Same |
| Storage | Adafruit SPI Flash SD breakout, **XTSD 2 GB** (soldered SD chip, not a microSD slot: foot impacts) | Same; decision row 30 Oct |
| Battery | Pimoroni LiPo 500 mAh: 37 × 30.5 × 5.3 mm (approx.), "100mm JST terminated lead", protection with "4.2V charging cut-off and 2.4V emergency discharge cut-off" (Pimoroni product page) | Decision row 15 Nov |
| Board carrier | Sunhayato UB-RPI02 perfboard, 65 × 56 × 1.6 mm, 2.54 mm pitch (RS 189-2286), Raspberry Pi HAT-size; corner holes about 3.5 mm from each edge (Imran, ruler) | Decision row 15 Nov |
| Order | Pimoroni #ZJ55CA1L4, £99.97 for both pods (guide budget £50; reimbursement open) | Project log order table; HANDOVER open questions |

### 3b. Pod and enclosure decisions (chronological)

| Date | Decision | Reason | Alternatives rejected |
| :--- | :--- | :--- | :--- |
| 29 Oct | Order both pod sets; build and validate one first | Dr Rizvi, 26 Oct: "the idea is great. Just build it" | Single pod |
| 29 Oct | 6-DoF LSM6DSOX | Metrics need accelerometer and gyroscope only | 9-DoF boards, MPU-6050 |
| 30 Oct | Soldered SD chip over a microSD slot | Foot impacts on every step | microSD breakout |
| 8 to 10 Nov | Enclosure v1 to v3 (boards on posts, 90 × 46 × 31 mm) | Keep header pins; USB-C at the heel | Trimming pins |
| 10 Nov | v3.1: lid posts moved 0.5 mm into walls | Bambu Studio flagged non-manifold edges (posts tangent to walls) | |
| 12 Nov | **Controls: Feather onboard Boot and Reset** (Boot short = start/stop, long = deep sleep; Reset = wake); no tactile switches | Simpler build, no extra wiring; switches being retired at Pimoroni | 12 mm tactile switches |
| 13 Nov | **v4: perfboard layout**, wiring underneath; attach with tape or strap over the shoe top, not laces | Soldering loose wires and mounting three boards was hard; ACE had no M2 or M2.5 screws | Breadboard and jumper wires (intermittent contacts under impact) |
| 13 Nov | **Build pod 2**; asymmetry stays | Asymmetry is a central fatigue marker | Single pod |
| 15 Nov | Lid button recess over Reset and Boot for an Apple SIM tool; larger LED windows; engraved RST, BOOT, USB, L/R | v3: SIM tool could not reach the button (about 11 mm gap) | Narrow wells (tool handle would not fit) |
| 16 Nov | v4.1/v4.2 from measurements; 17 mm headroom; 7 mm gap under the perfboard; pegs 2.5 mm after a printed peg test strip; pry notch | Measured cable bend about 25 mm natural / 15 mm pressed; button tops 7 to 8 mm above the perfboard | 2.6 mm pegs (four-hole alignment risk) |
| 17 Nov | v4.3 proposed (on hold): tray with posts replaces the loose divider; lid clamps the stack | Test print: divider edges about 0.6 mm thick broke, divider rattled and was hard to remove | Enlarging the pod (+6 mm per side) |

**Pod numbers:** enclosure v4.2 outside 70 × 69 × 37.1 mm (79 mm across strap ears); bench tests T1 to T4 (IMU pass on 6 faces; SD write 854 KB/s; 60 s at 500 Hz, 0 lost; gauge 3.99 V, 76%); pod mass and battery life not measured. Open when the pods resume: v4.3 tray and pin-trim decision, soldering both pods, Lid R print, on-shoe test.

## 4. Figures available or to make

- Photo of the phones laced in on the feet (to take on the next run).
- Fusion screenshots of pod v4.x (design history; optional).
- Photo of boards on the perfboard (Imran, 13 Nov chat).

## 5. Source index (read these in full)

| File | What is in it |
| :--- | :--- |
| `Cowork OS/Masters/Modules/Sensing and IoT/Project/00-project-log.md` | **Decisions** table (enclosure rows 8 to 17 Nov; phone rows 19 to 25 Nov), Hardware and bill of materials, order table, Tests, Milestones, scope v0.5, S2 research questions |
| `Cowork OS/Masters/Modules/Sensing and IoT/HANDOVER.md` | Current state, next steps, open questions, log |
| `Cowork OS/.../Sensing and IoT/Project/3D Prints/v1/` and `v2/` | Printed 3MF and G-code files (v3 and v4.x) |
| Fusion 360, Default Project: "Running Pod" (v3.1) and "Running Pod v4" (v4.2: Base, Divider, Lid L, Lid R, Peg test strip, Reference parts) | CAD; user parameters prefixed `v4_` |
| `running-pod/docs/wiring.md`, `docs/test-plan.md`, `docs/worklog.md` | Wiring and bench test detail (Firmware thread) |
| Codex outputs `/Users/imranrizkiputranto/Documents/Codex/2026-11-19/handover-sensing-and-iot-term-project/outputs/` and Fusion "iphone 16 pod" | Phone cradle v1, coupon, PRINT A/B/C (not used) |
| Foot Pod Architecture artifact: https://claude.ai/artifact/Qzm4jWTAs2vhjySK9jQawA | Earlier hardware proposal (23 Oct): parts list, alternatives, cloud options |

## 6. Literature used by this thread

None beyond product pages (Pimoroni, RS, Raspberry Pi "Introducing Raspberry Pi HATs"). Background-knowledge items (e.g. self-tapping screws in PLA, slicer settings) are not for citation.

## 7. AI use (for the AI notice)

Claude (hardware thread, then the main thread) modelled every pod enclosure version in Fusion 360 through scripts, chose layouts and tolerances with Imran, and wrote these notes; GPT (Codex) modelled the phone cradle variants (19 to 20 Nov, not used); Imran measured, printed, test-fitted and decided.
