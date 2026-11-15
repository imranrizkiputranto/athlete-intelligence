/*
 * pod_logger.ino: run logger for one running pod
 * -----------------------------------------------
 * Project : Load-Aware Run Coach (DESE71003 Sensing and IoT, Imperial College London)
 * Hardware: Adafruit ESP32-C6 Feather + LSM6DSOX IMU (STEMMA QT) + SPI Flash SD (XTSD 2 GB)
 *           + 500 mAh LiPo. Wiring as docs/wiring.md (SD chip select on IO7).
 * Author  : written by Claude Code (AI) for Imran Rizki Putranto, 2026-11-08.
 *           v0.1.1 (2026-11-15): block transfer ("blk") for reliable USB copy.
 *           Sampling core reused from firmware/bench_test (T3).
 *
 * What it does
 *   - Boot button, short press: start a run / stop the run.
 *   - Boot button, hold 3 s while idle: Wi-Fi sync (upload unsynced runs to the laptop
 *     receiver, set the clock by NTP), then Wi-Fi off again.
 *   - Each run is written to /RUNS/RUNnnnn.BIN (format: log_format.h, version 2):
 *     6 IMU channels at SAMPLE_HZ with microsecond timestamps.
 *   - Per-run summary appended to /RUNS/RUNLOG.CSV (samples, missed, battery, stop reason).
 *   - Files are never deleted automatically. A file is marked synced (in /RUNS/SYNCED.TXT)
 *     only after the receiving end confirms the CRC-32 checksum.
 *   - The run stops by itself if the battery stays below BATT_STOP_V (protects the cell
 *     and closes the file cleanly before the board browns out), or after MAX_RUN_S.
 *
 * Red LED (pin 15)
 *   idle: one short blink every 2 s     recording: one short blink every 0.5 s
 *   Wi-Fi sync: on/off every 0.25 s     error or low battery: 3 quick flashes every 2 s
 *
 * USB serial commands (115200; one per line). Used by tools/pod_usb_copy.py:
 *   help | status | list | get NAME | blk NAME OFFSET LEN | ack NAME CRC | start | stop | wifi
 *   mkdummy MB (test file for T5/T7) | delete-synced YES
 *
 * Build: board "Adafruit Feather ESP32-C6", esp32 core 3.3.12, USB CDC On Boot: Enabled,
 *        Partition Scheme: "Huge APP (3MB No OTA/1MB SPIFFS)" (Wi-Fi build is too big for Default).
 * Wi-Fi needs secrets.h (copy firmware/secrets.h.example into this folder; git-ignored).
 * Without secrets.h everything except Wi-Fi sync still works.
 */

#include <Wire.h>
#include <SPI.h>
#include <SD.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include <time.h>
#include <Adafruit_LSM6DSOX.h>
#include <Adafruit_MAX1704X.h>
#include "log_format.h"

#if __has_include("secrets.h")
  #include "secrets.h"
  #define HAVE_SECRETS 1
#else
  #define HAVE_SECRETS 0
  #define POD_ID "pod"
#endif

// =============================================================================
// CONFIG: pins and tunables. Pins match firmware/bench_test (all verified on the
// bench, 7 to 8 Nov). Change here and record the change in docs/worklog.md.
// =============================================================================
#define FIRMWARE_VERSION   "pod_logger v0.1.1"
#define SERIAL_BAUD        115200

const uint8_t  PIN_I2C_SDA      = 19;
const uint8_t  PIN_I2C_SCL      = 18;
const uint8_t  PIN_STEMMA_POWER = 20;
const uint8_t  PIN_SPI_SCK      = 21;
const uint8_t  PIN_SPI_MOSI     = 22;
const uint8_t  PIN_SPI_MISO     = 23;
const uint8_t  PIN_SD_CS        = 7;
const uint8_t  PIN_LED          = 15;
const uint8_t  PIN_BUTTON       = 9;     // Boot button, LOW when pressed. Do not hold it
                                         // while pressing Reset: that enters the bootloader.
const uint32_t SD_SPI_HZ        = 10000000UL;
const uint32_t I2C_HZ           = 400000UL;

const uint8_t  IMU_ADDR         = 0x6A;
const lsm6ds_accel_range_t IMU_ACCEL_RANGE = LSM6DS_ACCEL_RANGE_16_G;
const lsm6ds_gyro_range_t  IMU_GYRO_RANGE  = LSM6DS_GYRO_RANGE_2000_DPS;
const lsm6ds_data_rate_t   IMU_ODR         = LSM6DS_RATE_833_HZ;   // decision D4 (open)
const uint16_t IMU_ODR_HZ_X10   = 8330;
const uint16_t ACCEL_UG_PER_LSB = 488;
const uint32_t GYRO_UDPS_PER_LSB = 70000;
const uint16_t IMU_SETTLE_MS    = 200;
const uint8_t  IMU_DISCARD_READINGS = 10;

const uint16_t SAMPLE_HZ        = 500;
const uint16_t RING_RECORDS     = 2048;   // 4.1 s of buffer at 500 Hz (T3: high-water 256)
const uint16_t SD_BLOCK_RECORDS = 256;    // 4 KB writes
const uint32_t FLUSH_EVERY_MS   = 10000;  // a crash loses at most about 10 s of a run

const float    BATT_STOP_V      = 3.30;   // stop the run below this (3 checks in a row)
const uint8_t  BATT_STOP_COUNT  = 3;
const float    BATT_MIN_START_V = 3.50;   // refuse to start below this (when on battery)
const uint32_t BATT_CHECK_TICKS = 2500;   // read the gauge every 5 s at 500 Hz
const uint32_t MAX_RUN_S        = 3UL * 3600UL;

const uint32_t DEBOUNCE_MS      = 40;
const uint32_t LONG_PRESS_MS    = 3000;
const uint32_t BOOT_IGNORE_MS   = 1500;   // ignore the button just after power-up

const uint32_t WIFI_CONNECT_TIMEOUT_MS = 20000;
const uint32_t NTP_TIMEOUT_MS   = 8000;
const uint16_t HTTP_TIMEOUT_MS  = 30000;

#define RUN_DIR    "/RUNS"
#define SYNC_LIST  "/RUNS/SYNCED.TXT"
#define RUN_LOG    "/RUNS/RUNLOG.CSV"
// =============================================================================

const uint8_t REG_STATUS   = 0x1E;   // IMU status register (bit0 accel, bit1 gyro new data)
const uint8_t REG_OUTX_L_G = 0x22;   // gyro X,Y,Z then accel X,Y,Z, 12 bytes little-endian

enum PodState { IDLE, RECORDING, SYNCING, FAULT };
PodState state = IDLE;
const char *faultReason = "";

Adafruit_LSM6DSOX imu;
Adafruit_MAX17048 gauge;
bool imuReady = false, sdReady = false, gaugeReady = false;

// ---------------------------------------------------------------- sampling ---
static Record ring[RING_RECORDS];
static volatile uint32_t ringHead = 0, ringTail = 0;
static Record block[SD_BLOCK_RECORDS];
static hw_timer_t *sampleTimer = nullptr;
static TaskHandle_t samplerTask = nullptr;
static volatile bool sampling = false;

struct RunStats {
  uint32_t ticks, captured, missed, overflows, i2cErrors, stale;
  uint32_t highWater, readUsMax, firstT, lastT;
};
static volatile RunStats st;
static volatile float vbatLatest = 0;
static volatile uint8_t lowBattCount = 0;

// current run
File runFile;
uint16_t runNumber = 0;
char runName[16] = "";
uint32_t runStartMs = 0, lastFlushMs = 0, maxWriteUs = 0, recordsWritten = 0;
float vbatAtStart = 0;
uint32_t startUnix = 0;
bool writeError = false;

// ------------------------------------------------------------------ CRC-32 ---
// Standard CRC-32 (IEEE 802.3, the same as Python's zlib.crc32).
static uint32_t crcTable[256];
void crcInit() {
  for (uint32_t i = 0; i < 256; i++) {
    uint32_t c = i;
    for (int k = 0; k < 8; k++) c = (c & 1) ? 0xEDB88320UL ^ (c >> 1) : c >> 1;
    crcTable[i] = c;
  }
}
uint32_t crcUpdate(uint32_t crc, const uint8_t *buf, size_t n) {
  crc = ~crc;
  for (size_t i = 0; i < n; i++) crc = crcTable[(crc ^ buf[i]) & 0xFF] ^ (crc >> 8);
  return ~crc;
}
uint32_t fileCrc(const char *path) {
  File f = SD.open(path, FILE_READ);
  if (!f) return 0;
  static uint8_t buf[4096];
  uint32_t crc = 0;
  int n;
  while ((n = f.read(buf, sizeof(buf))) > 0) crc = crcUpdate(crc, buf, n);
  f.close();
  return crc;
}
String crcHex(uint32_t crc) { char s[9]; snprintf(s, sizeof(s), "%08lx", (unsigned long)crc); return String(s); }

// ------------------------------------------------------------------ I2C/IMU ---
int readReg8(uint8_t addr, uint8_t reg) {
  Wire.beginTransmission(addr);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) return -1;
  if (Wire.requestFrom(addr, (size_t)1) != 1) return -1;
  return Wire.read();
}

bool readImuRaw(Record &r, bool &fresh) {
  int s = readReg8(IMU_ADDR, REG_STATUS);
  if (s < 0) return false;
  fresh = (s & 0x03) == 0x03;
  Wire.beginTransmission(IMU_ADDR);
  Wire.write(REG_OUTX_L_G);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(IMU_ADDR, (size_t)12) != 12) return false;
  uint8_t b[12];
  for (uint8_t i = 0; i < 12; i++) b[i] = Wire.read();
  for (uint8_t k = 0; k < 3; k++) {
    r.gyro[k]  = (int16_t)(b[2 * k] | (b[2 * k + 1] << 8));
    r.accel[k] = (int16_t)(b[6 + 2 * k] | (b[6 + 2 * k + 1] << 8));
  }
  return true;
}

bool setupImu() {
  if (!imu.begin_I2C(IMU_ADDR, &Wire)) return false;
  imu.setAccelRange(IMU_ACCEL_RANGE);
  imu.setGyroRange(IMU_GYRO_RANGE);
  imu.setAccelDataRate(IMU_ODR);
  imu.setGyroDataRate(IMU_ODR);
  delay(IMU_SETTLE_MS);                       // start-up transient seen on 7 Nov
  for (uint8_t i = 0; i < IMU_DISCARD_READINGS; i++) {
    sensors_event_t a, g, t; imu.getEvent(&a, &g, &t); delay(5);
  }
  return true;
}

// Battery voltage outside a run (the sampler reads it during a run).
float readVbat() {
  if (!gaugeReady) return 0;
  return gauge.cellVoltage();
}

// --------------------------------------------------------- sampler task/ISR ---
void IRAM_ATTR onSampleTick() {
  st.ticks = st.ticks + 1;
  BaseType_t woken = pdFALSE;
  vTaskNotifyGiveFromISR(samplerTask, &woken);
  portYIELD_FROM_ISR(woken);
}

// High priority: pre-empts the SD writer in loop(), so SD stalls only fill the ring.
void samplerTaskFn(void *) {
  uint32_t sinceBatt = 0;
  for (;;) {
    uint32_t pending = ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
    if (!sampling) continue;
    if (pending > 1) st.missed = st.missed + (pending - 1);

    Record r; bool fresh = false;
    uint32_t t0 = micros();
    r.t_us = t0;
    if (!readImuRaw(r, fresh)) { st.i2cErrors = st.i2cErrors + 1; continue; }
    uint32_t readUs = micros() - t0;
    if (readUs > st.readUsMax) st.readUsMax = readUs;
    if (!fresh) st.stale = st.stale + 1;
    if (st.captured == 0) st.firstT = t0;
    st.lastT = t0;

    uint32_t used = ringHead - ringTail;
    if (used >= RING_RECORDS) { st.overflows = st.overflows + 1; continue; }
    ring[ringHead % RING_RECORDS] = r;
    ringHead = ringHead + 1;
    st.captured = st.captured + 1;
    if (used + 1 > st.highWater) st.highWater = used + 1;

    // Battery check on the same task so the I2C bus is never shared between tasks.
    if (++sinceBatt >= BATT_CHECK_TICKS && gaugeReady) {
      sinceBatt = 0;
      float v = gauge.cellVoltage();
      vbatLatest = v;
      if (v > 2.5 && v < BATT_STOP_V) lowBattCount = lowBattCount + 1;
      else lowBattCount = 0;           // below 2.5 V means no battery (USB power): ignore
    }
  }
}

// ------------------------------------------------------------------ files ---
bool mountSD() {
  SPI.begin(PIN_SPI_SCK, PIN_SPI_MISO, PIN_SPI_MOSI, PIN_SD_CS);
  if (!SD.begin(PIN_SD_CS, SPI, SD_SPI_HZ)) return false;
  if (!SD.exists(RUN_DIR)) SD.mkdir(RUN_DIR);
  return true;
}

bool isRunFile(const char *name) {           // RUNnnnn.BIN (runs) or TESTnnnn.BIN (mkdummy)
  size_t n = strlen(name);
  bool run  = n == 11 && strncmp(name, "RUN", 3) == 0;
  bool test = n == 12 && strncmp(name, "TEST", 4) == 0;
  return (run || test) && strcmp(name + n - 4, ".BIN") == 0;
}

bool isSynced(const char *name) {
  File f = SD.open(SYNC_LIST, FILE_READ);
  if (!f) return false;
  bool found = false;
  while (f.available() && !found) {
    String line = f.readStringUntil('\n');
    found = line.startsWith(String(name) + " ");
  }
  f.close();
  return found;
}

void markSynced(const char *name, uint32_t crc) {
  File f = SD.open(SYNC_LIST, FILE_APPEND);
  if (!f) return;
  f.print(name); f.print(' '); f.println(crcHex(crc));
  f.close();
}

uint16_t nextRunNumber() {
  uint16_t maxN = 0;
  File dir = SD.open(RUN_DIR);
  if (!dir) return 1;
  for (File f = dir.openNextFile(); f; f = dir.openNextFile()) {
    const char *n = f.name();
    if (strncmp(n, "RUN", 3) == 0 && strlen(n) == 11) {
      uint16_t v = (uint16_t)atoi(n + 3);
      if (v > maxN) maxN = v;
    }
    f.close();
  }
  dir.close();
  return maxN + 1;
}

uint32_t clockUnix() {
  time_t now = time(nullptr);
  return now > 1700000000 ? (uint32_t)now : 0;   // 0 = clock never set by NTP
}

// -------------------------------------------------------------- run control ---
bool startRun() {
  if (state != IDLE) return false;
  if (!imuReady || !sdReady) {
    Serial.println(F("ERR not_ready (IMU or SD missing)"));
    state = FAULT; faultReason = !imuReady ? "imu_missing" : "sd_missing";
    return false;
  }
  float v = readVbat();
  if (v > 2.5 && v < BATT_MIN_START_V) {
    Serial.print(F("ERR battery_low ")); Serial.println(v, 3);
    state = FAULT; faultReason = "battery_low";
    return false;
  }

  runNumber = nextRunNumber();
  snprintf(runName, sizeof(runName), "RUN%04u.BIN", runNumber);
  String path = String(RUN_DIR) + "/" + runName;
  runFile = SD.open(path, FILE_WRITE);
  if (!runFile) { Serial.println(F("ERR cannot_create_file")); return false; }

  startUnix = clockUnix();
  LogHeader h; memset(&h, 0, sizeof(h));
  memcpy(h.magic, "RPOD", 4);
  h.version = 2; h.recordBytes = sizeof(Record); h.sampleHz = SAMPLE_HZ;
  h.imuOdrHzX10 = IMU_ODR_HZ_X10; h.accelUgPerLsb = ACCEL_UG_PER_LSB; h.runNumber = runNumber;
  h.gyroUdpsPerLsb = GYRO_UDPS_PER_LSB; h.startMicros = micros(); h.startUnix = startUnix;
  strncpy(h.podId, POD_ID, sizeof(h.podId) - 1);
  strncpy(h.firmware, FIRMWARE_VERSION, sizeof(h.firmware) - 1);
  runFile.write((uint8_t *)&h, sizeof(h));

  ringHead = 0; ringTail = 0;
  memset((void *)&st, 0, sizeof(st));
  lowBattCount = 0; vbatAtStart = v; vbatLatest = v;
  maxWriteUs = 0; recordsWritten = 0; writeError = false;
  runStartMs = millis(); lastFlushMs = runStartMs;

  sampling = true;
  timerWrite(sampleTimer, 0);
  timerAlarm(sampleTimer, 1000000UL / SAMPLE_HZ, true, 0);
  timerStart(sampleTimer);
  state = RECORDING;
  Serial.print(F("RUN START ")); Serial.print(runName);
  Serial.print(F(" vbat=")); Serial.print(v, 3);
  Serial.print(F(" clock=")); Serial.println(startUnix ? "ntp" : "unset");
  return true;
}

uint32_t drainRing(bool force) {
  uint32_t avail = ringHead - ringTail;
  if (avail == 0 || (!force && avail < SD_BLOCK_RECORDS)) return 0;
  uint32_t n = avail < SD_BLOCK_RECORDS ? avail : SD_BLOCK_RECORDS;
  for (uint32_t i = 0; i < n; i++) block[i] = ring[(ringTail + i) % RING_RECORDS];
  ringTail = ringTail + n;
  uint32_t w0 = micros();
  size_t bytes = n * sizeof(Record);
  if (runFile.write((uint8_t *)block, bytes) != bytes) writeError = true;
  uint32_t dt = micros() - w0;
  if (dt > maxWriteUs) maxWriteUs = dt;
  recordsWritten += n;
  return n;
}

void stopRun(const char *reason) {
  if (state != RECORDING) return;
  timerStop(sampleTimer);
  sampling = false;
  delay(5);
  while (ringHead != ringTail) drainRing(true);
  runFile.close();
  float vEnd = vbatLatest;
  float durS = (millis() - runStartMs) / 1000.0;
  float hz = (st.captured > 1 && st.lastT != st.firstT) ? (st.captured - 1) / ((st.lastT - st.firstT) / 1e6) : 0;

  // One line per run, for the report (R1: samples kept per run).
  bool newLog = !SD.exists(RUN_LOG);
  File log = SD.open(RUN_LOG, FILE_APPEND);
  if (log) {
    if (newLog) log.println(F("file,pod,start_unix,duration_s,samples,missed,overflows,i2c_errors,stale,rate_hz,max_write_ms,ring_high_water,vbat_start,vbat_end,stop_reason,firmware"));
    log.printf("%s,%s,%lu,%.1f,%lu,%lu,%lu,%lu,%lu,%.3f,%.2f,%lu,%.3f,%.3f,%s,%s\n",
               runName, POD_ID, (unsigned long)startUnix, durS, (unsigned long)st.captured,
               (unsigned long)st.missed, (unsigned long)st.overflows, (unsigned long)st.i2cErrors,
               (unsigned long)st.stale, hz, maxWriteUs / 1000.0, (unsigned long)st.highWater,
               vbatAtStart, vEnd, reason, FIRMWARE_VERSION);
    log.close();
  }
  state = IDLE;
  Serial.printf("RUN STOP %s reason=%s duration_s=%.1f samples=%lu missed=%lu overflows=%lu "
                "i2c_errors=%lu rate_hz=%.3f max_write_ms=%.2f ring_high_water=%lu vbat_end=%.3f\n",
                runName, reason, durS, (unsigned long)st.captured, (unsigned long)st.missed,
                (unsigned long)st.overflows, (unsigned long)st.i2cErrors, hz, maxWriteUs / 1000.0,
                (unsigned long)st.highWater, vEnd);
}

// ------------------------------------------------------------------- LED ---
void updateLed() {
  uint32_t t = millis();
  bool on = false;
  switch (state) {
    case IDLE:      on = (t % 2000) < 50; break;
    case RECORDING: on = (t % 500) < 50; break;
    case SYNCING:   on = (t % 500) < 250; break;
    case FAULT: { uint32_t p = t % 2000; on = p < 450 && (p % 150) < 60; break; }
  }
  digitalWrite(PIN_LED, on ? HIGH : LOW);
}

// ---------------------------------------------------------------- button ---
// Returns 1 for a short press (on release), 2 once when a hold reaches LONG_PRESS_MS.
int pollButton() {
  static bool stable = false, lastRaw = false, longFired = false;
  static uint32_t changedAt = 0, pressedAt = 0;
  uint32_t now = millis();
  if (now < BOOT_IGNORE_MS) return 0;
  bool raw = digitalRead(PIN_BUTTON) == LOW;
  if (raw != lastRaw) { lastRaw = raw; changedAt = now; }
  if (now - changedAt < DEBOUNCE_MS || raw == stable) {
    if (stable && !longFired && now - pressedAt >= LONG_PRESS_MS) { longFired = true; return 2; }
    return 0;
  }
  stable = raw;
  if (stable) { pressedAt = now; longFired = false; return 0; }
  return longFired ? 0 : 1;   // released: short press unless the long press already fired
}

// ----------------------------------------------------------- Wi-Fi sync ---
void wifiSync() {
#if !HAVE_SECRETS
  Serial.println(F("ERR no_secrets (copy firmware/secrets.h.example to firmware/pod_logger/secrets.h)"));
  return;
#else
  if (state != IDLE) { Serial.println(F("ERR busy")); return; }
  state = SYNCING;
  Serial.print(F("WIFI connecting to ")); Serial.println(WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  uint32_t t0 = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t0 < WIFI_CONNECT_TIMEOUT_MS) { updateLed(); delay(50); }
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println(F("ERR wifi_connect_failed"));
    WiFi.disconnect(true); WiFi.mode(WIFI_OFF);
    state = IDLE; return;
  }
  Serial.printf("WIFI connected ip=%s rssi=%d connect_ms=%lu\n", WiFi.localIP().toString().c_str(),
                WiFi.RSSI(), (unsigned long)(millis() - t0));

  // Set the clock so later runs carry a UTC start time (kept while the pod stays powered).
  configTime(0, 0, "pool.ntp.org", "time.google.com");
  uint32_t n0 = millis();
  while (!clockUnix() && millis() - n0 < NTP_TIMEOUT_MS) { updateLed(); delay(100); }
  Serial.print(F("WIFI clock ")); Serial.println(clockUnix() ? "set" : "not_set");

  uint16_t ok = 0, failed = 0;
  File dir = SD.open(RUN_DIR);
  for (File e = dir ? dir.openNextFile() : File(); e; e = dir.openNextFile()) {
    char name[16]; strncpy(name, e.name(), sizeof(name) - 1); name[sizeof(name) - 1] = 0;
    size_t size = e.size();
    e.close();
    if (!isRunFile(name) || isSynced(name)) continue;
    String path = String(RUN_DIR) + "/" + name;
    uint32_t crc = fileCrc(path.c_str());

    HTTPClient http;
    http.setTimeout(HTTP_TIMEOUT_MS);
    String url = String(RECEIVER_URL) + "/upload/" + POD_ID + "/" + name;
    http.begin(url);
    http.addHeader("Content-Type", "application/octet-stream");
    http.addHeader("X-Pod-Key", POD_API_KEY);
    http.addHeader("X-CRC32", crcHex(crc));
    File f = SD.open(path, FILE_READ);
    uint32_t u0 = millis();
    int code = http.sendRequest("PUT", &f, size);
    String resp = http.getString();
    uint32_t ms = millis() - u0;
    f.close();
    http.end();

    bool confirmed = (code == 200) && resp.indexOf(crcHex(crc)) >= 0;
    if (confirmed) { markSynced(name, crc); ok++; } else { failed++; }
    Serial.printf("UPLOAD %s bytes=%u ms=%lu kbps=%.1f rssi=%d http=%d %s\n", name, (unsigned)size,
                  (unsigned long)ms, ms ? size / 1024.0 / (ms / 1000.0) : 0, WiFi.RSSI(), code,
                  confirmed ? "synced" : "NOT_SYNCED");
    updateLed();
  }
  if (dir) dir.close();
  WiFi.disconnect(true);
  WiFi.mode(WIFI_OFF);
  state = IDLE;
  Serial.printf("WIFI done uploaded=%u failed=%u\n", ok, failed);
#endif
}

// -------------------------------------------------------- serial commands ---
uint32_t lastGetCrc = 0;
char lastGetName[16] = "";

void cmdList() {
  Serial.println(F("LIST BEGIN"));
  File dir = SD.open(RUN_DIR);
  for (File e = dir ? dir.openNextFile() : File(); e; e = dir.openNextFile()) {
    if (isRunFile(e.name()))
      Serial.printf("FILE %s %u %s\n", e.name(), (unsigned)e.size(), isSynced(e.name()) ? "synced" : "unsynced");
    e.close();
  }
  if (dir) dir.close();
  Serial.println(F("LIST END"));
}

// Protocol: "DATA NAME SIZE\n", then SIZE raw bytes, then "CRC xxxxxxxx\n".
void cmdGet(const String &name) {
  String path = String(RUN_DIR) + "/" + name;
  File f = SD.open(path, FILE_READ);
  if (!isRunFile(name.c_str()) || !f) { Serial.print(F("ERR no_such_file ")); Serial.println(name); return; }
  size_t size = f.size();
  Serial.setTxTimeoutMs(2000);              // wait for the laptop rather than drop bytes
  Serial.printf("DATA %s %u\n", name.c_str(), (unsigned)size);
  static uint8_t buf[2048];
  uint32_t crc = 0; int n;
  while ((n = f.read(buf, sizeof(buf))) > 0) {
    crc = crcUpdate(crc, buf, n);
    size_t off = 0;
    while (off < (size_t)n) off += Serial.write(buf + off, n - off);
    updateLed();
  }
  f.close();
  Serial.print(F("CRC ")); Serial.println(crcHex(crc));
  Serial.flush();
  Serial.setTxTimeoutMs(100);
  lastGetCrc = crc;
  strncpy(lastGetName, name.c_str(), sizeof(lastGetName) - 1);
}

// Block transfer (v0.1.1). The USB serial driver in esp32 core 3.3.12 (HWCDC) can
// silently drop queued bytes when it briefly sees the host as disconnected, while
// write() still reports success (worklog, 15 Nov). So the laptop fetches a file in
// blocks, each with its own CRC-32, and re-requests any block that arrives damaged.
// Protocol: "blk NAME OFFSET LEN" -> "BLK NAME OFFSET N CRC\n" then N raw bytes
// (N = LEN, or less at the end of the file; 0 past the end).
// The pod also chains the block CRCs into a whole-file CRC while blocks arrive in
// order (a retry of the last block is allowed), so "ack" can check the laptop's
// whole-file CRC without re-reading the file.
#define BLK_MAX 8192
char blkName[16] = "";
uint32_t blkLastOff = 0, blkNextOff = 0, blkCrcBefore = 0, blkCrcAfter = 0;
bool blkChainOk = false;

void cmdBlk(const String &arg) {
  int s1 = arg.indexOf(' '), s2 = arg.indexOf(' ', s1 + 1);
  if (s1 <= 0 || s2 <= s1) { Serial.println(F("ERR usage: blk NAME OFFSET LEN")); return; }
  String name = arg.substring(0, s1);
  uint32_t off = (uint32_t)strtoul(arg.substring(s1 + 1, s2).c_str(), nullptr, 10);
  uint32_t len = (uint32_t)strtoul(arg.substring(s2 + 1).c_str(), nullptr, 10);
  if (len > BLK_MAX) len = BLK_MAX;
  File f = SD.open(String(RUN_DIR) + "/" + name, FILE_READ);
  if (!isRunFile(name.c_str()) || !f) { Serial.print(F("ERR no_such_file ")); Serial.println(name); return; }
  uint32_t size = f.size();
  uint32_t n = (off >= size) ? 0 : min(len, size - off);
  static uint8_t buf[BLK_MAX];
  if (n && (!f.seek(off) || f.read(buf, n) != (int)n)) { f.close(); Serial.println(F("ERR sd_read")); return; }
  f.close();
  uint32_t crc = crcUpdate(0, buf, n);

  // Whole-file CRC chain: start at 0, continue in order, allow a retry of the last block.
  bool same = (name == blkName);
  uint32_t base; bool ok;
  if (off == 0)                                     { base = 0;            ok = true; }
  else if (same && blkChainOk && off == blkNextOff) { base = blkCrcAfter;  ok = true; }
  else if (same && blkChainOk && off == blkLastOff) { base = blkCrcBefore; ok = true; }
  else                                              { base = 0;            ok = false; }
  strncpy(blkName, name.c_str(), sizeof(blkName) - 1);
  blkChainOk = ok; blkLastOff = off; blkNextOff = off + n;
  blkCrcBefore = base; blkCrcAfter = crcUpdate(base, buf, n);
  if (ok && off + n == size) {                      // last block: whole-file CRC known
    lastGetCrc = blkCrcAfter;
    strncpy(lastGetName, name.c_str(), sizeof(lastGetName) - 1);
  }

  Serial.setTxTimeoutMs(2000);
  Serial.printf("BLK %s %lu %lu %s\n", name.c_str(), (unsigned long)off, (unsigned long)n, crcHex(crc).c_str());
  size_t sent = 0;
  while (sent < n) sent += Serial.write(buf + sent, n - sent);
  Serial.flush();
  Serial.setTxTimeoutMs(100);
  updateLed();
}

void cmdAck(const String &name, const String &crcText) {
  uint32_t crc = (name == lastGetName) ? lastGetCrc : fileCrc((String(RUN_DIR) + "/" + name).c_str());
  if (crcText.equalsIgnoreCase(crcHex(crc))) {
    if (!isSynced(name.c_str())) markSynced(name.c_str(), crc);
    Serial.print(F("SYNCED ")); Serial.println(name);
  } else {
    Serial.print(F("ERR crc_mismatch ")); Serial.println(name);
  }
}

void cmdStatus() {
  uint16_t total = 0, unsynced = 0;
  File dir = SD.open(RUN_DIR);
  for (File e = dir ? dir.openNextFile() : File(); e; e = dir.openNextFile()) {
    if (isRunFile(e.name())) { total++; if (!isSynced(e.name())) unsynced++; }
    e.close();
  }
  if (dir) dir.close();
  float v = (state == RECORDING) ? vbatLatest : readVbat();
  const char *s = state == IDLE ? "idle" : state == RECORDING ? "recording" : state == SYNCING ? "syncing" : "fault";
  Serial.printf("STATUS state=%s pod=%s fw=\"%s\" imu=%d sd=%d vbat=%.3f files=%u unsynced=%u clock=%s wifi_config=%d",
                s, POD_ID, FIRMWARE_VERSION, imuReady, sdReady, v, total, unsynced,
                clockUnix() ? "ntp" : "unset", HAVE_SECRETS);
  if (state == FAULT) Serial.printf(" fault=%s", faultReason);
  Serial.println();
}

// Writes a file of MB megabytes for the transfer-speed tests (T5, T7).
void cmdMakeDummy(int mb) {
  if (mb < 1 || mb > 100) { Serial.println(F("ERR mkdummy needs 1 to 100 (MB)")); return; }
  char name[16]; snprintf(name, sizeof(name), "TEST%04d.BIN", mb);
  String path = String(RUN_DIR) + "/" + name;
  SD.remove(path);
  File f = SD.open(path, FILE_WRITE);
  static uint8_t buf[4096];
  for (size_t i = 0; i < sizeof(buf); i++) buf[i] = (uint8_t)(i * 7 + 3);
  uint32_t t0 = millis();
  for (int i = 0; f && i < mb * 256; i++) { f.write(buf, sizeof(buf)); if ((i & 63) == 0) updateLed(); }
  if (f) f.close();
  Serial.printf("DUMMY %s bytes=%lu write_ms=%lu\n", name, (unsigned long)mb * 1048576UL, (unsigned long)(millis() - t0));
}

void cmdDeleteSynced(const String &confirm) {
  if (confirm != "YES") { Serial.println(F("ERR type: delete-synced YES (deletes only files already confirmed on the laptop)")); return; }
  File list = SD.open(SYNC_LIST, FILE_READ);
  uint16_t deleted = 0;
  while (list && list.available()) {
    String line = list.readStringUntil('\n'); line.trim();
    int sp = line.indexOf(' ');
    if (sp <= 0) continue;
    String path = String(RUN_DIR) + "/" + line.substring(0, sp);
    if (SD.exists(path) && SD.remove(path)) deleted++;
  }
  if (list) list.close();
  SD.remove(SYNC_LIST);
  Serial.printf("DELETED %u\n", deleted);
}

void handleLine(String line) {
  line.trim();
  if (!line.length()) return;
  int sp = line.indexOf(' ');
  String cmd = sp < 0 ? line : line.substring(0, sp);
  String arg = sp < 0 ? "" : line.substring(sp + 1);
  cmd.toLowerCase();

  if (cmd == "stop") { if (state == RECORDING) stopRun("serial"); else Serial.println(F("ERR not_recording")); return; }
  if (cmd == "status") { cmdStatus(); return; }
  if (state == RECORDING) { Serial.println(F("ERR busy_recording (only status and stop work during a run)")); return; }
  if (state == FAULT && cmd != "help") { state = IDLE; }   // any command clears a fault indication

  if (cmd == "help" || cmd == "h") {
    Serial.println(F(FIRMWARE_VERSION));
    Serial.println(F("Commands: status | list | get NAME | blk NAME OFF LEN | ack NAME CRC | start | stop | wifi | mkdummy MB | delete-synced YES"));
    Serial.println(F("Button: short press start/stop a run; hold 3 s when idle for Wi-Fi sync."));
  }
  else if (cmd == "list")  cmdList();
  else if (cmd == "get")   cmdGet(arg);
  else if (cmd == "blk")   cmdBlk(arg);
  else if (cmd == "ack")   { int s2 = arg.indexOf(' '); cmdAck(arg.substring(0, s2), arg.substring(s2 + 1)); }
  else if (cmd == "start") startRun();
  else if (cmd == "wifi")  wifiSync();
  else if (cmd == "mkdummy") cmdMakeDummy(arg.toInt());
  else if (cmd == "delete-synced") cmdDeleteSynced(arg);
  else { Serial.print(F("ERR unknown_command ")); Serial.println(cmd); }
}

void pollSerial() {
  static String buf;
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') { handleLine(buf); buf = ""; }
    else if (c != '\r' && buf.length() < 80) buf += c;
  }
}

// ------------------------------------------------------------ setup/loop ---
void setup() {
  Serial.begin(SERIAL_BAUD);
  pinMode(PIN_LED, OUTPUT);
  pinMode(PIN_BUTTON, INPUT_PULLUP);
  pinMode(PIN_STEMMA_POWER, OUTPUT);
  digitalWrite(PIN_STEMMA_POWER, HIGH);
  delay(10);
  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);
  Wire.setClock(I2C_HZ);
  crcInit();
  WiFi.mode(WIFI_OFF);

  imuReady = setupImu();
  sdReady = mountSD();
  gaugeReady = gauge.begin(&Wire);
  if (gaugeReady) { delay(200); gauge.cellVoltage(); }   // first reading can be 0 V (seen 8 Nov)

  xTaskCreate(samplerTaskFn, "sampler", 4096, nullptr, configMAX_PRIORITIES - 2, &samplerTask);
  sampleTimer = timerBegin(1000000);
  timerAttachInterrupt(sampleTimer, &onSampleTick);
  timerStop(sampleTimer);

  if (!imuReady || !sdReady) { state = FAULT; faultReason = !imuReady ? "imu_missing" : "sd_missing"; }
  Serial.printf("BOOT %s pod=%s imu=%d sd=%d gauge=%d wifi_config=%d\n",
                FIRMWARE_VERSION, POD_ID, imuReady, sdReady, gaugeReady, HAVE_SECRETS);
}

void loop() {
  pollSerial();
  int press = pollButton();

  if (state == RECORDING) {
    drainRing(false);
    uint32_t now = millis();
    if (now - lastFlushMs >= FLUSH_EVERY_MS) { runFile.flush(); lastFlushMs = now; }
    if (press)                                  stopRun("button");
    else if (lowBattCount >= BATT_STOP_COUNT)   stopRun("low_battery");
    else if (writeError)                        stopRun("sd_write_error");
    else if (now - runStartMs >= MAX_RUN_S * 1000UL) stopRun("max_duration");
  } else if (state == IDLE || state == FAULT) {
    if (press == 1) { if (state == FAULT) state = IDLE; startRun(); }
    else if (press == 2) { if (state == FAULT) state = IDLE; wifiSync(); }
  }
  updateLed();
  delay(1);
}
