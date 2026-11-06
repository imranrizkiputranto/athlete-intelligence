# Wiring

Step-by-step breadboard guide with diagrams: `docs/setup-guide.html`. Feather labels below are as printed on the board (Adafruit board file, 6 Nov).

Pin numbers here must match the CONFIG block at the top of `firmware/bench_test/bench_test.ino`. If you change one, change both and note it in `docs/worklog.md`.

**Do all wiring with the USB cable and battery unplugged.**

## Pod: Adafruit ESP32-C6 Feather

```
                 STEMMA QT cable (JST-SH, 50 mm)
  ESP32-C6 Feather  <====================>  LSM6DSOX IMU (I2C 0x6A)
   (SDA IO19, SCL IO18, 3V3, GND, power switched by IO20)

  ESP32-C6 Feather  ---- 6 wires ---->  SPI Flash SD (XTSD 2 GB)
   3V -> VIN, GND -> GND, SCK -> SCK, MO -> MOSI, MI -> MISO, IO7 -> CS

  500 mAh LiPo  -> JST-PH battery socket (CHECK POLARITY FIRST)
```

### IMU (LSM6DSOX, ADA4438)

| Feather | IMU | Notes |
| :--- | :--- | :--- |
| STEMMA QT socket | STEMMA QT socket (either one) | One cable carries 3V3, GND, SDA, SCL. Feather SDA is IO19, SCL is IO18 |
| (IO20) | (power to the STEMMA QT socket) | IO20 must be HIGH for the socket to have power. The esp32 core's board file does this before `setup()`; the sketch repeats it so the dependency is visible |

IMU address is 0x6A by default (0x6B if the ADR jumper is bridged). The board accepts 3 to 5 V.

### Storage (SPI Flash SD Card, XTSD 2 GB, ADA6038)

| Feather pin | SD breakout pin | Wire colour (suggested) |
| :--- | :--- | :--- |
| 3V | VIN | red |
| GND | GND | black |
| SCK (IO21) | SCK | yellow |
| MO (IO22, MOSI) | MOSI | blue |
| MI (IO23, MISO) | MISO | green |
| IO7 | CS | purple |

The breakout's logic level follows VIN, so powering it from 3V3 gives 3.3 V logic, matching the ESP32-C6. Leave the breakout's own 3V3 output pin unconnected.

### Battery

- 500 mAh LiPo (Pimoroni BAT0003) into the Feather's JST-PH socket.
- **Before the first connection:** check with a multimeter that the battery lead's red (+) wire lands on the socket pin marked + on the Feather. Adafruit warns that wrong polarity can destroy the board. Pimoroni describes the lead only as "standard 2-pole JST", so do not assume.

### Pins used and why

| GPIO | Use | Source |
| :--- | :--- | :--- |
| IO18, IO19 | I2C SCL, SDA (STEMMA QT) | Adafruit guide, pinouts page; core variant `pins_arduino.h` |
| IO20 | STEMMA QT and NeoPixel power | Adafruit guide; core `variant.cpp` (`initVariant`) |
| IO21, IO22, IO23 | SPI SCK, MOSI, MISO | Adafruit guide; core variant |
| IO7 | SD chip select | Our choice (decision D3) |
| IO15 | Red LED, lit while T3 is logging | Adafruit guide; core variant (`LED_BUILTIN = 15`) |
| IO9 | Boot button and NeoPixel data: **not used** | Adafruit guide: "The NeoPixel and Boot button are both connected to IO9" |

**Why IO7 for CS:** not shared with anything on the board, and not one of the boot strapping pins named by Espressif (GPIO8, GPIO9; esptool "Boot mode selection" page, ESP32-C6). The datasheet's full strapping-pin table has not been read yet: confirm IO7 is not on it before the final build. Fallback: IO0 (the core's default `SS`). Avoid IO9 (boot button and NeoPixel), IO15 (LED), IO8 (strapping).

## Interim: Arduino Nano Every (wiring and solder checks only)

Use this only to check the IMU and SD solder joints while the Feather is not yet soldered. Timing and power results do **not** carry over to the ESP32-C6.

The Nano Every pin numbers below are background knowledge, not from a datasheet I have read: **check them against the labels printed on your board.**

| Nano Every | LSM6DSOX IMU | SD breakout |
| :--- | :--- | :--- |
| 5V | VIN | VIN |
| GND | GND | GND |
| A4 (SDA) | SDA | |
| A5 (SCL) | SCL | |
| D13 (SCK) | | SCK |
| D12 (MISO) | | MISO |
| D11 (MOSI) | | MOSI |
| D10 | | CS |

Both breakouts accept 3 to 5 V (Adafruit pinouts pages), so 5 V is fine here. With a STEMMA QT to male-header cable you can use the IMU's socket; otherwise use its soldered header pins.

Build and upload `bench_test` for the Nano Every; only commands `1` (T1) and `2` (T2) do anything on it.
