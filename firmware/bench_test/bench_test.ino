/*
 * bench_test.ino: bench tests T1 to T4 for the running pod
 * ---------------------------------------------------------
 * Project : Load-Aware Run Coach (DESE71003 Sensing and IoT, Imperial College London)
 * Hardware: Adafruit ESP32-C6 Feather (ADA5933) + LSM6DSOX 6-DoF IMU (ADA4438, STEMMA QT)
 *           + Adafruit SPI Flash SD Card XTSD 2 GB (ADA6038) + 500 mAh LiPo.
 *           Also builds for an Arduino Nano Every (T1 and T2 only, wiring checks).
 * Author  : written by Claude Code (AI) for Imran Rizki Putranto, 2026-11-04.
 *           See docs/ai-use.md for attribution.
 *
 * Tests (send the character over the Serial Monitor at 115200 baud):
 *   1  T1  I2C scan, IMU identity, 5 s of readings (expect about 9.81 m/s^2 at rest)
 *   2  T2  mount SD chip, write 4 KB pattern, read back and compare, time a 1 MB write
 *   3  T3  log 6 channels at T3_SAMPLE_HZ for T3_DURATION_S (60 s) to SD; count missed samples
 *   l  T3 long version: T3_LONG_DURATION_S (600 s = 10 min)
 *   4  T4  battery voltage and percentage from the MAX17048 fuel gauge (ESP32-C6 only)
 *   a  run T1, T2, T4, then T3
 *   h  help
 *
 * Pass criteria and procedure: docs/test-plan.md. Wiring: docs/wiring.md.
 *
 * Build settings for the ESP32-C6 Feather (Arduino IDE: Tools menu):
 *   Board "Adafruit Feather ESP32-C6", esp32 core 3.3.12,
 *   USB CDC On Boot: "Enabled"  <-- required, otherwise Serial goes to the TX/RX
 *                                   pins (UART0) and the Serial Monitor stays blank.
 */

#include <Wire.h>
#include <SPI.h>
#include <SD.h>
#include <Adafruit_LSM6DSOX.h>
#include "log_format.h"   // binary log file layout (Record, LogHeader)

#if defined(ARDUINO_ARCH_ESP32)
  #define POD_ESP32 1
  #include <Adafruit_MAX1704X.h>
#else
  #define POD_ESP32 0
#endif

// =============================================================================
// CONFIG: every pin number and tunable lives here. Change nothing below this
// block when rewiring; change it here and note the change in docs/worklog.md.
// =============================================================================
#define FIRMWARE_VERSION   "bench_test v0.3 (2026-11-08)"
#define SERIAL_BAUD        115200

#if POD_ESP32
  // ---- Adafruit ESP32-C6 Feather (pins from Adafruit learn guide "pinouts" page
  //      and the core variant file variants/adafruit_feather_esp32c6/pins_arduino.h)
  #define BOARD_NAME          "Adafruit ESP32-C6 Feather"
  const uint8_t PIN_I2C_SDA      = 19;   // IO19, shared with STEMMA QT
  const uint8_t PIN_I2C_SCL      = 18;   // IO18, shared with STEMMA QT
  const uint8_t PIN_STEMMA_POWER = 20;   // IO20 must be HIGH for STEMMA QT (core also sets it)
  const uint8_t PIN_SPI_SCK      = 21;   // IO21
  const uint8_t PIN_SPI_MOSI     = 22;   // IO22
  const uint8_t PIN_SPI_MISO     = 23;   // IO23
  const uint8_t PIN_SD_CS        = 7;    // IO7: chosen, see docs/decisions.md D3 (TBC on the bench)
  const uint8_t PIN_LED          = 15;   // red LED (LED_BUILTIN)
  const uint32_t SD_SPI_HZ       = 10000000UL;  // 10 MHz; drop to 4 MHz if T2 fails
  const uint32_t T2_SPEED_BYTES  = 1048576UL;   // 1 MB write-speed test
  const uint16_t IO_BUF_BYTES    = 512;
#else
  // ---- Arduino Nano Every (wiring checks only). Pin numbers are background
  //      knowledge: confirm against the labels printed on the board.
  #define BOARD_NAME          "Arduino Nano Every (wiring check only)"
  const uint8_t PIN_SD_CS        = 10;   // D10; SPI is D13 SCK, D12 MISO, D11 MOSI
  const uint8_t PIN_LED          = LED_BUILTIN;
  const uint32_t T2_SPEED_BYTES  = 65536UL;     // 64 KB: small board, small test
  const uint16_t IO_BUF_BYTES    = 128;         // 6 KB RAM on this board
#endif

const uint32_t I2C_HZ           = 400000UL;    // I2C fast mode
const uint8_t  IMU_ADDR         = 0x6A;        // LSM6DSOX default (0x6B if ADR jumper bridged)
const uint8_t  IMU_WHOAMI_REG   = 0x0F;        // library: LSM6DS_WHOAMI
const uint8_t  IMU_WHOAMI_VALUE = 0x6C;        // library: LSM6DSOX_CHIP_ID
const uint8_t  FUEL_GAUGE_ADDR  = 0x36;        // MAX17048 on the Feather

// IMU settings (enum values from Adafruit_LSM6DS.h). +-16 g and +-2000 dps match
// the validated foot-IMU studies in the project log (e.g. Bailey and Harle 2015).
const lsm6ds_accel_range_t IMU_ACCEL_RANGE = LSM6DS_ACCEL_RANGE_16_G;
const lsm6ds_gyro_range_t  IMU_GYRO_RANGE  = LSM6DS_GYRO_RANGE_2000_DPS;
// The IMU has fixed output data rates (ODR): 416 or 833 Hz are the nearest to 500 Hz.
// 833 Hz means every 2 ms read gets a fresh sample. See docs/decisions.md D4.
const lsm6ds_data_rate_t   IMU_ODR         = LSM6DS_RATE_833_HZ;
const uint16_t IMU_ODR_HZ_X10              = 8330;  // for the log header only
// Scale factors written into the log header (library Adafruit_LSM6DS.cpp, _read()):
const uint16_t ACCEL_UG_PER_LSB            = 488;    // 0.488 mg/LSB at +-16 g
const uint32_t GYRO_UDPS_PER_LSB           = 70000;  // 70 mdps/LSB at +-2000 dps
// After the IMU is (re)configured, wait and throw readings away before using any.
// 7 Nov bench run: the first reading after configuration read az = 29.96 m/s^2
// at rest, then settled at about 10.0. These values are a working choice, not
// datasheet figures.
const uint16_t IMU_SETTLE_MS               = 200;    // wait after configuration
const uint8_t  IMU_DISCARD_READINGS        = 10;     // then discard this many readings

// T3 logging test
const uint16_t T3_SAMPLE_HZ    = 500;    // target sampling rate
const uint16_t T3_DURATION_S      = 60;    // command 3: 60 s per test plan
const uint16_t T3_LONG_DURATION_S = 600;   // command l: 10 min, to catch rare SD write stalls
const uint16_t RING_RECORDS    = 2048;   // RAM buffer: 2048 x 16 B = 32 KB = 4.1 s at 500 Hz
const uint16_t SD_BLOCK_RECORDS = 256;   // write in 4 KB blocks (256 x 16 B)

// File names: 8.3 format so the same names work on the Nano's SD library.
#define T2_FILE  "/T2CHECK.BIN"
#define T2_SPEED_FILE "/T2SPEED.BIN"
#define T3_FILE  "/T3LOG.BIN"
// =============================================================================

// IMU register addresses used for the fast raw read in T3 (Adafruit_LSM6DS.h)
const uint8_t REG_STATUS  = 0x1E;   // bit0 XLDA (new accel), bit1 GDA (new gyro)
const uint8_t REG_OUTX_L_G = 0x22;  // 12 bytes: gyro X,Y,Z then accel X,Y,Z (little-endian)

Adafruit_LSM6DSOX imu;
bool imuReady = false;
bool sdReady  = false;
#if POD_ESP32
Adafruit_MAX17048 fuelGauge;
#endif

// ---------------------------------------------------------------- helpers ---
void printDivider(const __FlashStringHelper *title) {
  Serial.println();
  Serial.println(F("------------------------------------------------------------"));
  Serial.println(title);
  Serial.println(F("------------------------------------------------------------"));
}

void printResult(const __FlashStringHelper *test, bool pass) {
  Serial.print(test);
  Serial.println(pass ? F(": PASS") : F(": FAIL"));
}

// Read one register over I2C. Returns -1 if the device does not answer.
int readReg8(uint8_t addr, uint8_t reg) {
  Wire.beginTransmission(addr);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) return -1;
  if (Wire.requestFrom(addr, (size_t)1) != 1) return -1;
  return Wire.read();
}

void printHelp() {
  Serial.println();
  Serial.println(F(FIRMWARE_VERSION));
  Serial.print(F("Board: ")); Serial.println(F(BOARD_NAME));
  Serial.println(F("Commands: 1=T1 IMU  2=T2 SD  3=T3 60 s log  l=T3 10 min log  4=T4 battery  a=all  h=help"));
#if !POD_ESP32
  Serial.println(F("(Nano Every: T3 and T4 are ESP32-C6 only)"));
#endif
}

// Wait for the IMU to settle after configuration, then read and ignore a few
// samples so that start-up transients never enter a test result.
void discardSettlingReadings() {
  delay(IMU_SETTLE_MS);
  for (uint8_t i = 0; i < IMU_DISCARD_READINGS; i++) {
    sensors_event_t a, g, t;
    imu.getEvent(&a, &g, &t);
    delay(5);
  }
  Serial.print(F("(IMU settled: waited ")); Serial.print(IMU_SETTLE_MS);
  Serial.print(F(" ms, discarded ")); Serial.print(IMU_DISCARD_READINGS);
  Serial.println(F(" readings)"));
}

// ------------------------------------------------------------------- T1 ----
// I2C scan, IMU identity check, then 5 s of readings at 10 Hz with means.
bool runT1() {
  printDivider(F("T1: IMU detect and readings"));

  Serial.println(F("I2C scan:"));
  uint8_t found = 0;
  for (uint8_t addr = 1; addr < 127; addr++) {
    Wire.beginTransmission(addr);
    if (Wire.endTransmission() == 0) {
      Serial.print(F("  device at 0x")); Serial.println(addr, HEX);
      found++;
    }
  }
  if (found == 0) Serial.println(F("  none: check STEMMA QT cable, solder joints and power"));

  int who = readReg8(IMU_ADDR, IMU_WHOAMI_REG);
  Serial.print(F("WHO_AM_I at 0x")); Serial.print(IMU_ADDR, HEX);
  Serial.print(F(" = "));
  if (who < 0) Serial.println(F("no answer"));
  else { Serial.print(F("0x")); Serial.print(who, HEX);
         Serial.println(who == IMU_WHOAMI_VALUE ? F(" (LSM6DSOX, correct)") : F(" (UNEXPECTED)")); }

  imuReady = imu.begin_I2C(IMU_ADDR, &Wire);
  if (!imuReady) { printResult(F("T1"), false); return false; }
  imu.setAccelRange(IMU_ACCEL_RANGE);
  imu.setGyroRange(IMU_GYRO_RANGE);
  imu.setAccelDataRate(IMU_ODR);
  imu.setGyroDataRate(IMU_ODR);
  discardSettlingReadings();   // the first reading after configuration can be wrong (see worklog, 7 Nov)

  Serial.println(F("Keep the board still. 5 s of readings (ax ay az m/s^2 | gx gy gz rad/s | temp C):"));
  float sumA[3] = {0, 0, 0}, sumG[3] = {0, 0, 0};
  const uint8_t N = 50;
  for (uint8_t i = 0; i < N; i++) {
    sensors_event_t a, g, t;
    imu.getEvent(&a, &g, &t);
    sumA[0] += a.acceleration.x; sumA[1] += a.acceleration.y; sumA[2] += a.acceleration.z;
    sumG[0] += g.gyro.x;         sumG[1] += g.gyro.y;         sumG[2] += g.gyro.z;
    if (i % 5 == 0) {   // print 2 lines a second, keep all 50 for the means
      Serial.print(a.acceleration.x, 2); Serial.print(' ');
      Serial.print(a.acceleration.y, 2); Serial.print(' ');
      Serial.print(a.acceleration.z, 2); Serial.print(F(" | "));
      Serial.print(g.gyro.x, 3); Serial.print(' ');
      Serial.print(g.gyro.y, 3); Serial.print(' ');
      Serial.print(g.gyro.z, 3); Serial.print(F(" | "));
      Serial.println(t.temperature, 1);
    }
    delay(100);
  }
  float mA[3], mG[3];
  for (uint8_t k = 0; k < 3; k++) { mA[k] = sumA[k] / N; mG[k] = sumG[k] / N; }
  float mag = sqrt(mA[0] * mA[0] + mA[1] * mA[1] + mA[2] * mA[2]);

  Serial.print(F("Mean accel (m/s^2): ")); Serial.print(mA[0], 3); Serial.print(' ');
  Serial.print(mA[1], 3); Serial.print(' '); Serial.println(mA[2], 3);
  Serial.print(F("Magnitude: ")); Serial.print(mag, 3); Serial.println(F(" m/s^2 (pass: 9.31 to 10.31)"));
  Serial.print(F("Mean gyro (rad/s): ")); Serial.print(mG[0], 4); Serial.print(' ');
  Serial.print(mG[1], 4); Serial.print(' '); Serial.println(mG[2], 4);

  bool pass = (who == IMU_WHOAMI_VALUE) && fabs(mag - 9.81) <= 0.5 &&
              fabs(mG[0]) < 0.05 && fabs(mG[1]) < 0.05 && fabs(mG[2]) < 0.05;
  printResult(F("T1 (this orientation)"), pass);
  Serial.println(F("Repeat for all 6 faces of the board (docs/test-plan.md)."));
  return pass;
}

// ------------------------------------------------------------------- T2 ----
bool mountSD() {
  if (sdReady) return true;
#if POD_ESP32
  SPI.begin(PIN_SPI_SCK, PIN_SPI_MISO, PIN_SPI_MOSI, PIN_SD_CS);
  sdReady = SD.begin(PIN_SD_CS, SPI, SD_SPI_HZ);
#else
  sdReady = SD.begin(PIN_SD_CS);
#endif
  return sdReady;
}

// Known, position-dependent pattern so shifted or repeated blocks are caught.
uint8_t patternByte(uint32_t i) { return (uint8_t)((i * 31u + 7u) ^ (i >> 8)); }

bool runT2() {
  printDivider(F("T2: SD chip mount, write and read back"));
  if (!mountSD()) {
    Serial.println(F("Mount FAILED: check CS pin, SCK/MOSI/MISO wiring, VIN and GND; try a lower SD_SPI_HZ"));
    printResult(F("T2"), false);
    return false;
  }
  Serial.println(F("Mounted."));
#if POD_ESP32
  const char *types[] = {"none", "MMC", "SD", "SDHC", "unknown"};
  uint8_t ct = SD.cardType();
  Serial.print(F("Card type: ")); Serial.println(types[ct <= 4 ? ct : 4]);
  Serial.print(F("Card size: ")); Serial.print((uint32_t)(SD.cardSize() / (1024ULL * 1024ULL)));
  Serial.println(F(" MB"));
#endif

  static uint8_t buf[IO_BUF_BYTES];
  const uint32_t CHECK_BYTES = 4096;

  // 1) write the 4 KB pattern
  SD.remove(T2_FILE);
  File f = SD.open(T2_FILE, FILE_WRITE);
  if (!f) { Serial.println(F("Could not create file")); printResult(F("T2"), false); return false; }
  for (uint32_t pos = 0; pos < CHECK_BYTES; pos += IO_BUF_BYTES) {
    for (uint16_t j = 0; j < IO_BUF_BYTES; j++) buf[j] = patternByte(pos + j);
    f.write(buf, IO_BUF_BYTES);
  }
  f.close();

  // 2) read it back and compare byte for byte
  f = SD.open(T2_FILE, FILE_READ);
  uint32_t mismatches = 0, total = 0;
  if (f) {
    while (f.available()) {
      int n = f.read(buf, IO_BUF_BYTES);
      if (n <= 0) break;
      for (int j = 0; j < n; j++) if (buf[j] != patternByte(total + j)) mismatches++;
      total += n;
    }
    f.close();
  }
  bool readbackOk = (total == CHECK_BYTES) && (mismatches == 0);
  Serial.print(F("Read back ")); Serial.print(total); Serial.print(F(" bytes, mismatches: "));
  Serial.println(mismatches);

  // 3) write speed: T2_SPEED_BYTES in IO_BUF_BYTES blocks, including the final close
  for (uint16_t j = 0; j < IO_BUF_BYTES; j++) buf[j] = (uint8_t)j;
  SD.remove(T2_SPEED_FILE);
  f = SD.open(T2_SPEED_FILE, FILE_WRITE);
  uint32_t maxBlockUs = 0;
  uint32_t t0 = micros();
  for (uint32_t pos = 0; f && pos < T2_SPEED_BYTES; pos += IO_BUF_BYTES) {
    uint32_t b0 = micros();
    f.write(buf, IO_BUF_BYTES);
    uint32_t dt = micros() - b0;
    if (dt > maxBlockUs) maxBlockUs = dt;
  }
  if (f) f.close();
  uint32_t elapsedUs = micros() - t0;
  float kbps = (T2_SPEED_BYTES / 1024.0) / (elapsedUs / 1e6);
  Serial.print(F("Write speed: ")); Serial.print(kbps, 1);
  Serial.print(F(" KB/s over ")); Serial.print(T2_SPEED_BYTES / 1024); Serial.println(F(" KB (pass: >= 100 KB/s on the C6)"));
  Serial.print(F("Longest single block write: ")); Serial.print(maxBlockUs / 1000.0, 2); Serial.println(F(" ms"));

  bool pass = readbackOk;
#if POD_ESP32
  pass = pass && kbps >= 100.0;
#endif
  printResult(F("T2"), pass);
  return pass;
}

// ------------------------------------------------------------------- T4 ----
bool runT4() {
  printDivider(F("T4: battery voltage and percentage (MAX17048)"));
#if POD_ESP32
  if (!fuelGauge.begin(&Wire)) {
    Serial.println(F("MAX17048 not found at 0x36"));
    printResult(F("T4"), false);
    return false;
  }
  Serial.print(F("MAX17048 found, IC version 0x")); Serial.println(fuelGauge.getICversion(), HEX);
  float v = 0, p = 0;
  for (uint8_t i = 0; i < 5; i++) {
    v = fuelGauge.cellVoltage();
    p = fuelGauge.cellPercent();
    Serial.print(F("  ")); Serial.print(v, 3); Serial.print(F(" V  "));
    Serial.print(p, 1); Serial.println(F(" %"));
    delay(1000);
  }
  bool plausible = (v > 3.0 && v < 4.3 && p >= 0 && p <= 105);
  if (!plausible) Serial.println(F("Implausible reading: is the LiPo connected? (USB alone gives no cell voltage)"));
  Serial.println(F("Compare with a multimeter across the battery, USB unplugged (pass: within 0.05 V)."));
  printResult(F("T4 (plausibility only, multimeter check is manual)"), plausible);
  return plausible;
#else
  Serial.println(F("Skipped: the fuel gauge is on the ESP32-C6 Feather only."));
  return false;
#endif
}

// ------------------------------------------------------------------- T3 ----
// Design (single-core ESP32-C6):
//   hardware timer ISR every 2 ms  ->  notifies a high-priority sampler task
//   sampler task: reads IMU (status + 12 data bytes), timestamps, pushes to RAM ring
//   loop task (low priority): drains the ring to the SD chip in 4 KB blocks
// The sampler pre-empts the SD writer, so a slow SD write only fills the ring;
// samples are lost only if a tick is missed or the ring overflows. Both are counted.
#if POD_ESP32

// Record (16 B) and LogHeader (64 B) are defined in log_format.h.

static Record ring[RING_RECORDS];
static volatile uint32_t ringHead = 0;   // next slot the sampler writes (sampler only)
static volatile uint32_t ringTail = 0;   // next slot the writer reads (loop only)
static Record block[SD_BLOCK_RECORDS];

static hw_timer_t *sampleTimer = nullptr;
static TaskHandle_t samplerTask = nullptr;
static volatile bool sampling = false;

// statistics (written by the sampler, read after the run)
static volatile uint32_t isrTicks = 0, samplesCaptured = 0, missedTicks = 0;
static volatile uint32_t ringOverflows = 0, staleReads = 0, i2cErrors = 0;
static volatile uint32_t readUsSum = 0, readUsMax = 0, highWater = 0;
static volatile uint32_t firstT = 0, lastT = 0, minDt = 0xFFFFFFFF, maxDt = 0;

void IRAM_ATTR onSampleTick() {
  isrTicks = isrTicks + 1;
  BaseType_t woken = pdFALSE;
  vTaskNotifyGiveFromISR(samplerTask, &woken);
  portYIELD_FROM_ISR(woken);
}

// Fast raw IMU read: status register, then 12 data bytes in one burst.
bool readImuRaw(Record &r, bool &fresh) {
  int st = readReg8(IMU_ADDR, REG_STATUS);
  if (st < 0) return false;
  fresh = (st & 0x03) == 0x03;     // both accel and gyro had new data
  Wire.beginTransmission(IMU_ADDR);
  Wire.write(REG_OUTX_L_G);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(IMU_ADDR, (size_t)12) != 12) return false;
  uint8_t b[12];
  for (uint8_t i = 0; i < 12; i++) b[i] = Wire.read();
  for (uint8_t k = 0; k < 3; k++) {
    r.gyro[k]  = (int16_t)(b[2 * k]     | (b[2 * k + 1] << 8));
    r.accel[k] = (int16_t)(b[6 + 2 * k] | (b[6 + 2 * k + 1] << 8));
  }
  return true;
}

void samplerTaskFn(void *) {
  for (;;) {
    // Returns how many ticks arrived since we last ran; more than 1 means missed ticks.
    uint32_t pending = ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
    if (!sampling) continue;
    if (pending > 1) missedTicks += pending - 1;

    Record r;
    bool fresh = false;
    uint32_t t0 = micros();
    r.t_us = t0;
    if (!readImuRaw(r, fresh)) { i2cErrors = i2cErrors + 1; continue; }
    uint32_t readUs = micros() - t0;
    readUsSum += readUs;
    if (readUs > readUsMax) readUsMax = readUs;
    if (!fresh) staleReads = staleReads + 1;

    if (samplesCaptured > 0) {
      uint32_t dt = t0 - lastT;
      if (dt < minDt) minDt = dt;
      if (dt > maxDt) maxDt = dt;
    } else {
      firstT = t0;
    }
    lastT = t0;

    uint32_t used = ringHead - ringTail;          // unsigned wrap-safe
    if (used >= RING_RECORDS) { ringOverflows = ringOverflows + 1; continue; }
    ring[ringHead % RING_RECORDS] = r;
    ringHead = ringHead + 1;
    samplesCaptured = samplesCaptured + 1;
    if (used + 1 > highWater) highWater = used + 1;
  }
}

// Move up to SD_BLOCK_RECORDS records from the ring to the file. Returns records written.
uint32_t drainRing(File &f, uint32_t &maxWriteUs, bool force) {
  uint32_t avail = ringHead - ringTail;
  if (avail == 0 || (!force && avail < SD_BLOCK_RECORDS)) return 0;
  uint32_t n = avail < SD_BLOCK_RECORDS ? avail : SD_BLOCK_RECORDS;
  for (uint32_t i = 0; i < n; i++) block[i] = ring[(ringTail + i) % RING_RECORDS];
  ringTail += n;                                   // free the slots before the slow write
  uint32_t w0 = micros();
  f.write((uint8_t *)block, n * sizeof(Record));
  uint32_t dt = micros() - w0;
  if (dt > maxWriteUs) maxWriteUs = dt;
  return n;
}

bool runT3(uint16_t durationS) {
  printDivider(F("T3: 6 channels at T3_SAMPLE_HZ, dropped-sample count"));
  if (!imuReady) {
    imuReady = imu.begin_I2C(IMU_ADDR, &Wire);
    if (imuReady) {
      imu.setAccelRange(IMU_ACCEL_RANGE); imu.setGyroRange(IMU_GYRO_RANGE);
      imu.setAccelDataRate(IMU_ODR);     imu.setGyroDataRate(IMU_ODR);
      discardSettlingReadings();
    }
  }
  if (!imuReady) { Serial.println(F("IMU not found: run T1 first")); printResult(F("T3"), false); return false; }
  if (!mountSD())  { Serial.println(F("SD not mounted: run T2 first")); printResult(F("T3"), false); return false; }

  Serial.print(F("Rate ")); Serial.print(T3_SAMPLE_HZ); Serial.print(F(" Hz, duration "));
  Serial.print(durationS); Serial.print(F(" s, ring ")); Serial.print(RING_RECORDS);
  Serial.println(F(" records. Logging... (keep the board still or move it, either is fine)"));

  // reset statistics
  ringHead = 0; ringTail = 0;
  isrTicks = 0; samplesCaptured = 0; missedTicks = 0;
  ringOverflows = 0; staleReads = 0; i2cErrors = 0;
  readUsSum = 0; readUsMax = 0; highWater = 0;
  firstT = 0; lastT = 0; minDt = 0xFFFFFFFF; maxDt = 0;

  SD.remove(T3_FILE);
  File f = SD.open(T3_FILE, FILE_WRITE);
  if (!f) { Serial.println(F("Could not create log file")); printResult(F("T3"), false); return false; }

  LogHeader h;
  memset(&h, 0, sizeof(h));
  memcpy(h.magic, "RPOD", 4);
  h.version = 1; h.recordBytes = sizeof(Record); h.sampleHz = T3_SAMPLE_HZ;
  h.imuOdrHzX10 = IMU_ODR_HZ_X10; h.accelUgPerLsb = ACCEL_UG_PER_LSB;
  h.gyroUdpsPerLsb = GYRO_UDPS_PER_LSB; h.startMicros = micros();
  strncpy(h.firmware, FIRMWARE_VERSION, sizeof(h.firmware) - 1);
  f.write((uint8_t *)&h, sizeof(h));

  if (samplerTask == nullptr) {
    // Priority well above loop() (1) so sampling pre-empts SD writes.
    xTaskCreate(samplerTaskFn, "sampler", 4096, nullptr, configMAX_PRIORITIES - 2, &samplerTask);
  }
  if (sampleTimer == nullptr) {
    sampleTimer = timerBegin(1000000);            // 1 MHz timer clock: 1 tick = 1 us
    timerAttachInterrupt(sampleTimer, &onSampleTick);
  }

  digitalWrite(PIN_LED, HIGH);
  sampling = true;
  timerWrite(sampleTimer, 0);
  timerAlarm(sampleTimer, 1000000UL / T3_SAMPLE_HZ, true, 0);   // 2000 us, auto-reload, forever
  timerStart(sampleTimer);

  uint32_t maxWriteUs = 0, written = 0;
  uint32_t startMs = millis(), lastReport = startMs;
  while (millis() - startMs < (uint32_t)durationS * 1000UL) {
    written += drainRing(f, maxWriteUs, false);
    if (millis() - lastReport >= 10000) {           // progress every 10 s
      lastReport = millis();
      Serial.print(F("  t=")); Serial.print((lastReport - startMs) / 1000);
      Serial.print(F(" s  captured=")); Serial.print(samplesCaptured);
      Serial.print(F("  missed=")); Serial.print(missedTicks);
      Serial.print(F("  ring max=")); Serial.println(highWater);
    }
    delay(1);   // let the idle task run; sampler wakes on its own
  }

  // stop sampling, then flush whatever is left
  timerStop(sampleTimer);
  sampling = false;
  delay(5);
  while (ringHead != ringTail) written += drainRing(f, maxWriteUs, true);
  f.close();
  digitalWrite(PIN_LED, LOW);

  // ---- report
  uint32_t n = samplesCaptured;
  float spanS = (lastT - firstT) / 1e6;
  float achievedHz = (n > 1 && spanS > 0) ? (n - 1) / spanS : 0;
  Serial.println(F("Results:"));
  Serial.print(F("  timer ticks          ")); Serial.println(isrTicks);
  Serial.print(F("  samples captured     ")); Serial.println(n);
  Serial.print(F("  missed ticks         ")); Serial.println(missedTicks);
  Serial.print(F("  ring overflows       ")); Serial.println(ringOverflows);
  Serial.print(F("  I2C errors           ")); Serial.println(i2cErrors);
  Serial.print(F("  achieved rate        ")); Serial.print(achievedHz, 3); Serial.println(F(" Hz"));
  Serial.print(F("  interval min/max     ")); Serial.print(minDt); Serial.print(F(" / "));
  Serial.print(maxDt); Serial.println(F(" us"));
  Serial.print(F("  stale reads          ")); Serial.print(staleReads);
  Serial.println(F("  (IMU had no new sample since the last read)"));
  Serial.print(F("  I2C read mean/max    ")); Serial.print(n ? readUsSum / n : 0); Serial.print(F(" / "));
  Serial.print(readUsMax); Serial.println(F(" us"));
  Serial.print(F("  longest SD write     ")); Serial.print(maxWriteUs / 1000.0, 2); Serial.println(F(" ms"));
  Serial.print(F("  ring high-water      ")); Serial.print(highWater); Serial.print(F(" of "));
  Serial.println(RING_RECORDS);
  Serial.print(F("  records written      ")); Serial.println(written);

  // ---- verify the file: header, record count, timestamps increasing, no gap > 3 ms
  uint32_t fileRecords = 0, gaps = 0, nonIncreasing = 0, prevT = 0;
  bool headerOk = false;
  f = SD.open(T3_FILE, FILE_READ);
  if (f) {
    LogHeader rh;
    headerOk = (f.read((uint8_t *)&rh, sizeof(rh)) == sizeof(rh)) && memcmp(rh.magic, "RPOD", 4) == 0;
    Record r;
    while (f.read((uint8_t *)&r, sizeof(r)) == sizeof(r)) {
      if (fileRecords > 0) {
        if ((int32_t)(r.t_us - prevT) <= 0) nonIncreasing++;
        if (r.t_us - prevT > 3000) gaps++;
      }
      prevT = r.t_us;
      fileRecords++;
    }
    f.close();
  }
  Serial.print(F("  file: header ")); Serial.print(headerOk ? F("ok") : F("BAD"));
  Serial.print(F(", records ")); Serial.print(fileRecords);
  Serial.print(F(", gaps > 3 ms ")); Serial.print(gaps);
  Serial.print(F(", non-increasing ")); Serial.println(nonIncreasing);

  bool pass = missedTicks == 0 && ringOverflows == 0 && i2cErrors == 0 &&
              fabs(achievedHz - T3_SAMPLE_HZ) <= 0.5 &&
              headerOk && fileRecords == n && gaps == 0 && nonIncreasing == 0 &&
              highWater < RING_RECORDS / 2;
  printResult(F("T3"), pass);
  return pass;
}
#else
bool runT3(uint16_t) {
  printDivider(F("T3: skipped"));
  Serial.println(F("T3 timing is only meaningful on the ESP32-C6 Feather."));
  return false;
}
#endif

// ------------------------------------------------------------ setup/loop ---
void setup() {
  Serial.begin(SERIAL_BAUD);
  uint32_t t0 = millis();
  while (!Serial && millis() - t0 < 3000) delay(10);   // wait briefly for the monitor

  pinMode(PIN_LED, OUTPUT);
  digitalWrite(PIN_LED, LOW);

#if POD_ESP32
  pinMode(PIN_STEMMA_POWER, OUTPUT);       // the core's initVariant() already does this;
  digitalWrite(PIN_STEMMA_POWER, HIGH);    // repeated here so the dependency is visible
  delay(10);
  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);
#else
  Wire.begin();
#endif
  Wire.setClock(I2C_HZ);

  printHelp();
}

void loop() {
  if (!Serial.available()) return;
  char c = Serial.read();
  switch (c) {
    case '1': runT1(); break;
    case '2': runT2(); break;
    case '3': runT3(T3_DURATION_S); break;
    case 'l': case 'L': runT3(T3_LONG_DURATION_S); break;
    case '4': runT4(); break;
    case 'a': case 'A': {
      bool t1 = runT1(), t2 = runT2(), t4 = runT4(), t3 = runT3(T3_DURATION_S);
      printDivider(F("Summary"));
      printResult(F("T1"), t1); printResult(F("T2"), t2);
      printResult(F("T3"), t3); printResult(F("T4"), t4);
      break;
    }
    case 'h': case 'H': case '?': printHelp(); break;
    default: break;   // ignore newlines and other characters
  }
}
