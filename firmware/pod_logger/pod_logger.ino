/*
 * pod_logger.ino: run logger for one running pod
 * -----------------------------------------------
 * Project : Load-Aware Run Coach (DESE71003 Sensing and IoT, Imperial College London)
 * Hardware: Adafruit ESP32-C6 Feather + LSM6DSOX IMU (STEMMA QT) + SPI Flash SD (XTSD 2 GB)
 *           + 500 mAh LiPo. Wiring as docs/wiring.md (SD chip select on IO7).
 * Author  : written by Claude Code (AI) for Imran Rizki Putranto, 2026-11-08.
 *           Sampling core reused from firmware/bench_test (T3).
 *           v0.1.1 (2026-11-15): block transfer ("blk") for reliable USB copy.
 *           v0.2.3 (2026-11-18): SD SPI clock 4 MHz (was 10 MHz; files written in 4 KB
 *                                blocks could not be read back on pod 2, 18 Nov); "sdtest".
 *           v0.2.2 (2026-11-16): "sdcheck" (raw sector write test) and "format YES";
 *                                mkdummy reports a failed open.
 *           v0.2.1 (2026-11-15): SD start-up delay and retries (failed on battery power-up);
 *                                log download over USB (blk on .CSV logs).
 *           v0.2   (2026-11-15): run file format v3 (foot, clock, footer), deep sleep,
 *                                NeoPixel states, automatic optional Wi-Fi, SYNCLOG,
 *                                battery log, pod ID stored on the board.
 *
 * What it does
 *   - Boot button, short press: start a run / stop the run.
 *   - Boot button, hold 3 s: deep sleep (a running run is stopped and closed first).
 *     Reset wakes the pod. "Off" is deep sleep; the battery stays connected.
 *   - At wake and after each run, if secrets.h has a Wi-Fi network, the pod tries Wi-Fi
 *     for at most WIFI_ATTEMPT_MS: sets the clock by NTP and uploads unsynced runs.
 *     No network is normal, never a fault. A short press during the attempt cancels it
 *     and starts a run at once ("recording always wins").
 *   - Each run is written to /RUNS/RUNnnnn.BIN (format: log_format.h, version 3):
 *     6 IMU channels at SAMPLE_HZ with microsecond timestamps, then a footer with the
 *     run's counters and a CRC-32.
 *   - SD logs: /RUNS/RUNLOG.CSV (one line per run), /RUNS/SYNCLOG.CSV (one line per
 *     transfer or Wi-Fi attempt), /RUNS/BATTLOG.CSV (battery once a minute during runs).
 *   - Files are never deleted automatically. A file is marked synced (in /RUNS/SYNCED.TXT)
 *     only after the receiving end confirms the CRC-32 checksum.
 *   - The run stops by itself if the battery stays below BATT_STOP_V, or after MAX_RUN_S.
 *
 * Pod identity: stored on the board (not in the firmware), set once over serial:
 *   setid pod1   (pod1 = right foot, pod2 = left foot; Imran, 13 Nov)   setfoot R|L|U
 *   Fallback when never set: POD_ID / POD_FOOT from secrets.h, else "pod" and 'U'.
 *
 * NeoPixel (shares IO9 with the Boot button, so it is written briefly and the pin is
 * returned to the button between writes; unconfirmed on hardware, see worklog 15 Nov)
 *   idle: green blink every 2 s (amber if the battery is low)   recording: red
 *   Wi-Fi: blue   fault: amber, 3 quick flashes   going to sleep: white flash, then off
 * Red LED (pin 15)
 *   idle: one short blink every 2 s     recording: one short blink every 0.5 s
 *   Wi-Fi: on/off every 0.25 s          error or low battery: 3 quick flashes every 2 s
 *
 * USB serial commands (115200; one per line). Used by tools/pod_usb_copy.py:
 *   help | status | list | blk NAME OFFSET LEN | size NAME | get NAME | ack NAME CRC | start | stop
 *   wifi | sleep | setid NAME | setfoot R|L|U | mkdummy MB (T5/T7) | delete-synced YES
 *   sdcheck (raw SD test) | sdtest (1 MB write and read back) | format YES (erases the SD chip)
 *
 * Build: board "Adafruit Feather ESP32-C6", esp32 core 3.3.12, USB CDC On Boot: Enabled,
 *        Partition Scheme: "Huge APP (3MB No OTA/1MB SPIFFS)" (Wi-Fi build is too big for Default).
 * Wi-Fi needs secrets.h (copy firmware/secrets.h.example into this folder; git-ignored).
 * Without secrets.h everything except Wi-Fi still works.
 */

#include <Wire.h>
#include <SPI.h>
#include <SD.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include <Preferences.h>
#include <time.h>
#include <sys/time.h>
#include "esp_sntp.h"
#include "esp_sleep.h"
#include "driver/gpio.h"
#include <Adafruit_LSM6DSOX.h>
#include <Adafruit_MAX1704X.h>
#include "log_format.h"

#if __has_include("secrets.h")
  #include "secrets.h"
  #define HAVE_SECRETS 1
#else
  #define HAVE_SECRETS 0
#endif

// =============================================================================
// CONFIG: pins and tunables. Pins match firmware/bench_test (all verified on the
// bench, 7 to 8 Nov). Change here and record the change in docs/worklog.md.
// =============================================================================
#define FIRMWARE_VERSION   "pod_logger v0.2.3"
#define SERIAL_BAUD        115200

const uint8_t  PIN_I2C_SDA      = 19;
const uint8_t  PIN_I2C_SCL      = 18;
const uint8_t  PIN_STEMMA_POWER = 20;    // powers the STEMMA QT port (IMU) and the NeoPixel
const uint8_t  PIN_SPI_SCK      = 21;
const uint8_t  PIN_SPI_MOSI     = 22;
const uint8_t  PIN_SPI_MISO     = 23;
const uint8_t  PIN_SD_CS        = 7;
const uint8_t  PIN_LED          = 15;
const uint8_t  PIN_BUTTON       = 9;     // Boot button, LOW when pressed. Do not hold it
                                         // while pressing Reset: that enters the bootloader.
const uint8_t  PIN_PIXEL        = 9;     // NeoPixel data shares IO9 (variant: PIN_NEOPIXEL 9)
const uint32_t SD_SPI_HZ        = 4000000UL;    // 4 MHz (18 Nov): 10 MHz gave unreadable files on pod 2
                                                // on a breadboard; 4 MHz still gives about 400 KB/s (T2),
                                                // 50 times the 8 KB/s a run needs
const uint16_t POWER_SETTLE_MS  = 250;    // after power-up, before the first SD and IMU access
const uint8_t  SD_MOUNT_TRIES   = 5;      // a battery power-up left the SD chip unready (15 Nov)
const uint16_t SD_RETRY_MS      = 200;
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
const uint32_t BATT_LOG_EVERY_MS = 60000; // BATTLOG.CSV line once a minute during a run

const float    BATT_STOP_V      = 3.30;   // stop the run below this (3 checks in a row)
const uint8_t  BATT_STOP_COUNT  = 3;
const float    BATT_MIN_START_V = 3.50;   // refuse to start below this (when on battery)
const float    BATT_LOW_WARN_V  = 3.60;   // idle NeoPixel turns amber below this
const uint32_t BATT_CHECK_TICKS = 2500;   // read the gauge every 5 s at 500 Hz
const uint32_t MAX_RUN_S        = 3UL * 3600UL;

const uint32_t DEBOUNCE_MS      = 40;
const uint32_t LONG_PRESS_MS    = 3000;   // hold Boot this long for deep sleep
const uint32_t BOOT_IGNORE_MS   = 1500;   // ignore the button just after power-up

const uint32_t WIFI_ATTEMPT_MS  = 8000;   // scan + join + DHCP budget; then give up quietly
const uint32_t NTP_TIMEOUT_MS   = 3000;
const uint16_t HTTP_TIMEOUT_MS  = 30000;

const uint8_t  PIXEL_LEVEL      = 24;     // NeoPixel brightness (0 to 255), low to save power
const uint32_t PIXEL_REFRESH_MS = 5000;   // rewrite the colour (a button press can upset it)

#define RUN_DIR    "/RUNS"
#define SYNC_LIST  "/RUNS/SYNCED.TXT"
#define RUN_LOG    "/RUNS/RUNLOG.CSV"
#define SYNC_LOG   "/RUNS/SYNCLOG.CSV"
#define BATT_LOG   "/RUNS/BATTLOG.CSV"
// =============================================================================

const uint8_t REG_STATUS   = 0x1E;   // IMU status register (bit0 accel, bit1 gyro new data)
const uint8_t REG_OUTX_L_G = 0x22;   // gyro X,Y,Z then accel X,Y,Z, 12 bytes little-endian

const char *RUN_LOG_HEADER =
  "file,pod_id,foot,start_unix,clock_source,duration_s,samples,missed_ticks,ring_overflows,"
  "i2c_errors,write_errors,stale_reads,rate_hz,max_write_ms,ring_high_water,vbat_start_v,"
  "vbat_end_v,soc_start_pct,soc_end_pct,stop_reason,firmware";
const char *SYNC_LOG_HEADER =
  "time_unix,file,bytes,method,duration_ms,kbps,rssi_dbm,http_status,result,detail";

enum PodState { IDLE, RECORDING, SYNCING, FAULT };
PodState state = IDLE;
const char *faultReason = "";

enum StopReason : uint8_t { STOP_BUTTON = 1, STOP_LOW_BATT = 2, STOP_SD_ERROR = 3,
                            STOP_MAX_DURATION = 4, STOP_SERIAL = 5, STOP_SLEEP = 6 };
const char *resetReasonName() {
  switch (esp_reset_reason()) {
    case ESP_RST_POWERON: return "power_on";   case ESP_RST_EXT: return "reset_pin";
    case ESP_RST_SW: return "software";        case ESP_RST_PANIC: return "crash";
    case ESP_RST_INT_WDT: case ESP_RST_TASK_WDT: case ESP_RST_WDT: return "watchdog";
    case ESP_RST_DEEPSLEEP: return "deep_sleep"; case ESP_RST_BROWNOUT: return "brownout";
    default: return "other";
  }
}
const char *stopReasonName(uint8_t r) {
  switch (r) {
    case STOP_BUTTON: return "button";        case STOP_LOW_BATT: return "low_battery";
    case STOP_SD_ERROR: return "sd_write_error"; case STOP_MAX_DURATION: return "max_duration";
    case STOP_SERIAL: return "serial";        case STOP_SLEEP: return "sleep";
  }
  return "unknown";
}

Adafruit_LSM6DSOX imu;
Adafruit_MAX17048 gauge;
bool imuReady = false, sdReady = false, gaugeReady = false;

// identity (Preferences namespace "pod")
char podId[12] = "pod";
char podFoot = 'U';

// clock
volatile bool ntpEverSynced = false;
volatile uint32_t ntpSyncedAtMs = 0;
volatile uint32_t ntpSyncCount = 0;

// pending actions requested by the button while busy (Wi-Fi)
bool pendingStart = false, pendingSleep = false;
bool syncAfterRun = false, syncAtWake = false;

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
static volatile float vbatLatest = 0, socLatest = 0;
static volatile uint8_t lowBattCount = 0;

// current run
File runFile;
uint16_t runNumber = 0;
char runName[16] = "";
uint32_t runStartMs = 0, lastFlushMs = 0, lastBattLogMs = 0, maxWriteUs = 0, recordsWritten = 0;
uint32_t writeErrors = 0, runCrc = 0;
float vbatAtStart = 0, socAtStart = 0;
uint32_t startUnix = 0;
uint8_t clockSourceAtStart = 0;

// whole-file CRC of the last finished run, so an upload need not re-read the file
char lastRunCrcName[16] = "";
uint32_t lastRunWholeCrc = 0;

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
// Whole-file CRC read from the SD chip. abortFn (optional) is polled every 64 KB.
uint32_t fileCrc(const char *path, bool (*abortFn)() = nullptr, bool *aborted = nullptr) {
  if (aborted) *aborted = false;
  File f = SD.open(path, FILE_READ);
  if (!f) return 0;
  static uint8_t buf[4096];
  uint32_t crc = 0, count = 0;
  int n;
  while ((n = f.read(buf, sizeof(buf))) > 0) {
    crc = crcUpdate(crc, buf, n);
    if (abortFn && (++count & 15) == 0 && abortFn()) { if (aborted) *aborted = true; break; }
  }
  f.close();
  return crc;
}
String crcHex(uint32_t crc) { char s[9]; snprintf(s, sizeof(s), "%08lx", (unsigned long)crc); return String(s); }

// ------------------------------------------------------------------- clock ---
uint32_t clockUnix() {
  time_t now = time(nullptr);
  return now > 1700000000 ? (uint32_t)now : 0;   // 0 = clock never set by NTP
}
void onNtpSync(struct timeval *) {
  ntpEverSynced = true;
  ntpSyncedAtMs = millis();
  ntpSyncCount = ntpSyncCount + 1;
}
uint16_t ntpAgeS() {
  if (!ntpEverSynced) return 65535;
  uint32_t s = (millis() - ntpSyncedAtMs) / 1000;
  return s > 65534 ? 65535 : (uint16_t)s;
}

// ---------------------------------------------------------------- identity ---
bool validId(const String &s) {
  if (s.length() < 1 || s.length() > 11) return false;
  for (size_t i = 0; i < s.length(); i++) {
    char c = s[i];
    if (!(isalnum((unsigned char)c) || c == '-' || c == '_')) return false;
  }
  return true;
}
char footForId(const char *id) {
  if (strcmp(id, "pod1") == 0) return 'R';      // Imran, 13 Nov: pod1 = right foot
  if (strcmp(id, "pod2") == 0) return 'L';      // pod2 = left foot
  return 'U';
}
void loadIdentity() {
  Preferences p;
  p.begin("pod", true);
  String id = p.getString("id", "");
  uint8_t foot = p.getUChar("foot", 0);
  p.end();
#ifdef POD_ID
  if (!id.length()) id = POD_ID;
#endif
  if (!validId(id)) id = "pod";
  strncpy(podId, id.c_str(), sizeof(podId) - 1);
  podId[sizeof(podId) - 1] = 0;
  if (foot == 'R' || foot == 'L' || foot == 'U') podFoot = (char)foot;
  else {
#ifdef POD_FOOT
    podFoot = POD_FOOT;
#else
    podFoot = footForId(podId);
#endif
  }
}
void cmdSetId(const String &arg) {
  if (!validId(arg)) { Serial.println(F("ERR usage: setid NAME (1 to 11 letters, digits, - or _), e.g. setid pod1")); return; }
  Preferences p;
  p.begin("pod", false);
  p.putString("id", arg);
  p.putUChar("foot", (uint8_t)footForId(arg.c_str()));
  p.end();
  loadIdentity();
  Serial.printf("ID pod=%s foot=%c\n", podId, podFoot);
}
void cmdSetFoot(const String &arg) {
  char f = arg.length() == 1 ? toupper(arg[0]) : 0;
  if (f != 'R' && f != 'L' && f != 'U') { Serial.println(F("ERR usage: setfoot R|L|U")); return; }
  Preferences p;
  p.begin("pod", false);
  p.putUChar("foot", (uint8_t)f);
  p.end();
  loadIdentity();
  Serial.printf("ID pod=%s foot=%c\n", podId, podFoot);
}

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

// Battery outside a run (the sampler reads it during a run). 0 = no reading.
float readVbat() { return gaugeReady ? gauge.cellVoltage() : 0; }
float readSoc()  { return gaugeReady ? gauge.cellPercent() : 0; }
bool onBattery(float v) { return v > 2.5; }   // below 2.5 V: no battery (USB power only)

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
      socLatest = gauge.cellPercent();
      if (onBattery(v) && v < BATT_STOP_V) lowBattCount = lowBattCount + 1;
      else lowBattCount = 0;
    }
  }
}

// ------------------------------------------------------------------ files ---
// Mounts the SD chip, retrying: on 15 Nov a power-up on battery left the chip not
// answering the first attempt (USB power-ups never did).
bool mountSD() {
  static bool spiStarted = false;
  if (!spiStarted) { SPI.begin(PIN_SPI_SCK, PIN_SPI_MISO, PIN_SPI_MOSI, PIN_SD_CS); spiStarted = true; }
  for (uint8_t i = 0; i < SD_MOUNT_TRIES; i++) {
    if (SD.begin(PIN_SD_CS, SPI, SD_SPI_HZ)) {
      if (!SD.exists(RUN_DIR)) SD.mkdir(RUN_DIR);
      if (i) Serial.printf("SD mounted on try %u\n", i + 1);
      return true;
    }
    SD.end();
    delay(SD_RETRY_MS);
  }
  return false;
}

bool isRunFile(const char *name) {           // RUNnnnn.BIN (runs) or TESTnnnn.BIN (mkdummy)
  size_t n = strlen(name);
  bool run  = n == 11 && strncmp(name, "RUN", 3) == 0;
  bool test = n == 12 && strncmp(name, "TEST", 4) == 0;
  return (run || test) && strcmp(name + n - 4, ".BIN") == 0;
}
bool isRealRun(const char *name) { return isRunFile(name) && strncmp(name, "RUN", 3) == 0; }
bool isLogFile(const char *name) {           // SD logs the laptop may download with blk
  return !strcmp(name, "RUNLOG.CSV") || !strcmp(name, "SYNCLOG.CSV") || !strcmp(name, "BATTLOG.CSV") ||
         !strcmp(name, "SYNCED.TXT");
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

// Opens a CSV log for appending. If the file exists with a different header (an older
// firmware's columns), it is kept under a new name and a fresh file is started.
File openCsvLog(const char *path, const char *header) {
  if (SD.exists(path)) {
    File f = SD.open(path, FILE_READ);
    String first = f ? f.readStringUntil('\n') : String("");
    if (f) f.close();
    first.trim();
    if (first != header) {
      for (int i = 1; i < 100; i++) {
        char old[32]; snprintf(old, sizeof(old), "%.*sV%02d.CSV", (int)(strlen(path) - 4), path, i);
        if (!SD.exists(old)) { SD.rename(path, old); break; }
      }
    }
  }
  bool fresh = !SD.exists(path);
  File f = SD.open(path, FILE_APPEND);
  if (f && fresh) f.println(header);
  return f;
}

// One line per transfer or Wi-Fi attempt (contract section 8). Empty fields for n/a.
void syncLog(const char *file, uint32_t bytes, const char *method, uint32_t ms,
             int rssi, int http, const char *result, const char *detail) {
  if (!sdReady) return;
  File f = openCsvLog(SYNC_LOG, SYNC_LOG_HEADER);
  if (!f) return;
  char kbps[16] = "", rs[8] = "", hs[8] = "";
  if (bytes && ms) snprintf(kbps, sizeof(kbps), "%.1f", bytes / 1024.0 / (ms / 1000.0));
  if (rssi) snprintf(rs, sizeof(rs), "%d", rssi);
  if (http) snprintf(hs, sizeof(hs), "%d", http);
  f.printf("%lu,%s,%lu,%s,%lu,%s,%s,%s,%s,%s\n", (unsigned long)clockUnix(), file,
           (unsigned long)bytes, method, (unsigned long)ms, kbps, rs, hs, result, detail);
  f.close();
}

// ---------------------------------------------------------------- NeoPixel ---
// The NeoPixel's data line is IO9, the Boot button. Each write takes the pin for about
// 0.2 ms (80 us low so the pixel ignores the button's high level, 24 bits, 80 us low to
// latch), then gives it back to the button with its pull-up. A press pulls the line low
// and can upset the colour, so it is rewritten every PIXEL_REFRESH_MS.
bool pixelPowered = false;
uint32_t pixelShown = 0xFFFFFFFF, pixelWrittenAt = 0;

void pixelWrite(uint32_t rgb) {
  if (!pixelPowered) return;
  if (digitalRead(PIN_BUTTON) == LOW) return;        // button held: do not drive the line
  rmt_data_t d[26];
  d[0].level0 = 0; d[0].duration0 = 400; d[0].level1 = 0; d[0].duration1 = 400;   // 80 us low
  uint8_t c[3] = { (uint8_t)(rgb >> 8), (uint8_t)(rgb >> 16), (uint8_t)rgb };      // G, R, B
  int i = 1;
  for (int k = 0; k < 3; k++)
    for (int b = 7; b >= 0; b--, i++) {
      bool one = c[k] & (1 << b);
      d[i].level0 = 1; d[i].duration0 = one ? 8 : 4;      // 0.8 or 0.4 us high (10 MHz ticks)
      d[i].level1 = 0; d[i].duration1 = one ? 4 : 8;
    }
  d[25].level0 = 0; d[25].duration0 = 400; d[25].level1 = 0; d[25].duration1 = 400; // latch
  if (rmtInit(PIN_PIXEL, RMT_TX_MODE, RMT_MEM_NUM_BLOCKS_1, 10000000))
    rmtWrite(PIN_PIXEL, d, 26, 10);
  pinMode(PIN_BUTTON, INPUT_PULLUP);                   // back to the button (frees the RMT)
  pixelShown = rgb; pixelWrittenAt = millis();
}

uint32_t rgbScaled(uint8_t r, uint8_t g, uint8_t b) {
  return ((uint32_t)(r * PIXEL_LEVEL / 255) << 16) | ((uint32_t)(g * PIXEL_LEVEL / 255) << 8) |
         (uint32_t)(b * PIXEL_LEVEL / 255);
}

float vbatIdle = 0;   // refreshed every 10 s when idle, for the low-battery colour

void updatePixel() {
  uint32_t t = millis(), want = 0;
  switch (state) {
    case IDLE: {
      bool low = onBattery(vbatIdle) && vbatIdle < BATT_LOW_WARN_V;
      if ((t % 2000) < 80) want = low ? rgbScaled(255, 120, 0) : rgbScaled(0, 255, 0);
      break;
    }
    case RECORDING: want = rgbScaled(255, 0, 0); break;
    case SYNCING:   want = rgbScaled(0, 0, 255); break;
    case FAULT: { uint32_t p = t % 2000; if (p < 450 && (p % 150) < 60) want = rgbScaled(255, 120, 0); break; }
  }
  if (want != pixelShown || t - pixelWrittenAt >= PIXEL_REFRESH_MS) pixelWrite(want);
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
  if (state != RECORDING) updatePixel();     // recording: colour set once at start (see startRun)
  else if (t - pixelWrittenAt >= PIXEL_REFRESH_MS) pixelWrite(pixelShown);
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

// -------------------------------------------------------------- run control ---
bool startRun() {
  if (state != IDLE) return false;
  if (!sdReady)  sdReady = mountSD();             // a failed start-up gets another chance
  if (!imuReady) imuReady = setupImu();
  if (!imuReady || !sdReady) {
    Serial.println(F("ERR not_ready (IMU or SD missing)"));
    state = FAULT; faultReason = !imuReady ? "imu_missing" : "sd_missing";
    return false;
  }
  float v = readVbat();
  if (onBattery(v) && v < BATT_MIN_START_V) {
    Serial.print(F("ERR battery_low ")); Serial.println(v, 3);
    state = FAULT; faultReason = "battery_low";
    return false;
  }

  runNumber = nextRunNumber();
  snprintf(runName, sizeof(runName), "RUN%04u.BIN", runNumber);
  String path = String(RUN_DIR) + "/" + runName;
  runFile = SD.open(path, FILE_WRITE);
  if (!runFile) { Serial.println(F("ERR cannot_create_file")); return false; }

  struct timeval tv; gettimeofday(&tv, nullptr);
  uint32_t startMicros = micros();
  startUnix = clockUnix() ? (uint32_t)tv.tv_sec : 0;
  clockSourceAtStart = (startUnix && ntpEverSynced) ? 1 : 0;

  LogHeader h; memset(&h, 0, sizeof(h));
  memcpy(h.magic, "RPOD", 4);
  h.version = 3; h.recordBytes = sizeof(Record); h.sampleHz = SAMPLE_HZ;
  h.imuOdrHzX10 = IMU_ODR_HZ_X10; h.accelUgPerLsb = ACCEL_UG_PER_LSB; h.runNumber = runNumber;
  h.gyroUdpsPerLsb = GYRO_UDPS_PER_LSB; h.startMicros = startMicros; h.startUnix = startUnix;
  strncpy(h.podId, podId, sizeof(h.podId) - 1);
  h.foot = podFoot;
  h.clockSource = clockSourceAtStart;
  h.ntpAgeS = clockSourceAtStart ? ntpAgeS() : 65535;
  h.startUnixMs = startUnix ? (uint16_t)(tv.tv_usec / 1000) : 0;
  snprintf(h.firmware, sizeof(h.firmware), "%s", FIRMWARE_VERSION);   // 17 chars max + NUL
  runFile.write((uint8_t *)&h, sizeof(h));
  runCrc = crcUpdate(0, (uint8_t *)&h, sizeof(h));

  ringHead = 0; ringTail = 0;
  memset((void *)&st, 0, sizeof(st));
  lowBattCount = 0; vbatAtStart = v; vbatLatest = v;
  socAtStart = readSoc(); socLatest = socAtStart;
  maxWriteUs = 0; recordsWritten = 0; writeErrors = 0;
  runStartMs = millis(); lastFlushMs = runStartMs; lastBattLogMs = runStartMs;

  state = RECORDING;
  pixelWrite(rgbScaled(255, 0, 0));      // before sampling starts: keeps the RMT off the run
  sampling = true;
  timerWrite(sampleTimer, 0);
  timerAlarm(sampleTimer, 1000000UL / SAMPLE_HZ, true, 0);
  timerStart(sampleTimer);
  Serial.printf("RUN START %s pod=%s foot=%c vbat=%.3f clock=%s\n", runName, podId, podFoot, v,
                clockSourceAtStart ? "ntp" : "unset");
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
  size_t written = runFile.write((uint8_t *)block, bytes);
  uint32_t dt = micros() - w0;
  if (dt > maxWriteUs) maxWriteUs = dt;
  if (written != bytes) writeErrors++;
  runCrc = crcUpdate(runCrc, (uint8_t *)block, written);
  recordsWritten += written / sizeof(Record);
  return n;
}

void battLogLine() {
  File f = openCsvLog(BATT_LOG, "file,t_s,vbat_v,soc_pct");
  if (!f) return;
  f.printf("%s,%lu,%.3f,%.1f\n", runName, (unsigned long)((millis() - runStartMs) / 1000),
           (float)vbatLatest, (float)socLatest);
  f.close();
}

void stopRun(uint8_t reason) {
  if (state != RECORDING) return;
  timerStop(sampleTimer);
  sampling = false;
  delay(5);
  while (ringHead != ringTail) drainRing(true);
  uint32_t endMicros = micros();
  uint32_t durMs = millis() - runStartMs;
  float vEnd = vbatLatest, socEnd = socLatest;

  LogFooter ft; memset(&ft, 0, sizeof(ft));
  memcpy(ft.magic, "RPODEND", 8);
  ft.samples = recordsWritten; ft.missedTicks = st.missed; ft.ringOverflows = st.overflows;
  ft.i2cErrors = st.i2cErrors; ft.writeErrors = writeErrors; ft.staleReads = st.stale;
  ft.durationMs = durMs; ft.endMicros = endMicros; ft.maxWriteUs = maxWriteUs;
  ft.ringHighWater = (uint16_t)st.highWater;
  ft.vbatStartMv = onBattery(vbatAtStart) ? (uint16_t)(vbatAtStart * 1000 + 0.5f) : 0;
  ft.vbatEndMv   = onBattery(vEnd) ? (uint16_t)(vEnd * 1000 + 0.5f) : 0;
  ft.socStartX10 = (uint16_t)(socAtStart * 10 + 0.5f);
  ft.socEndX10   = (uint16_t)(socEnd * 10 + 0.5f);
  ft.stopReason = reason;
  ft.crc32 = runCrc;
  if (runFile.write((uint8_t *)&ft, sizeof(ft)) != sizeof(ft)) writeErrors++;
  runFile.close();
  lastRunWholeCrc = crcUpdate(runCrc, (uint8_t *)&ft, sizeof(ft));
  strncpy(lastRunCrcName, runName, sizeof(lastRunCrcName) - 1);

  float hz = (st.captured > 1 && st.lastT != st.firstT) ? (st.captured - 1) / ((st.lastT - st.firstT) / 1e6) : 0;
  File log = openCsvLog(RUN_LOG, RUN_LOG_HEADER);
  if (log) {
    log.printf("%s,%s,%c,%lu,%u,%.1f,%lu,%lu,%lu,%lu,%lu,%lu,%.3f,%.2f,%lu,%.3f,%.3f,%.1f,%.1f,%s,%s\n",
               runName, podId, podFoot, (unsigned long)startUnix, clockSourceAtStart, durMs / 1000.0,
               (unsigned long)recordsWritten, (unsigned long)st.missed, (unsigned long)st.overflows,
               (unsigned long)st.i2cErrors, (unsigned long)writeErrors, (unsigned long)st.stale, hz,
               maxWriteUs / 1000.0, (unsigned long)st.highWater, vbatAtStart, vEnd, socAtStart, socEnd,
               stopReasonName(reason), FIRMWARE_VERSION);
    log.close();
  }
  state = IDLE;
  Serial.printf("RUN STOP %s reason=%s duration_s=%.1f samples=%lu missed=%lu overflows=%lu "
                "i2c_errors=%lu write_errors=%lu rate_hz=%.3f max_write_ms=%.2f ring_high_water=%lu "
                "vbat_end=%.3f crc=%s\n",
                runName, stopReasonName(reason), durMs / 1000.0, (unsigned long)recordsWritten,
                (unsigned long)st.missed, (unsigned long)st.overflows, (unsigned long)st.i2cErrors,
                (unsigned long)writeErrors, hz, maxWriteUs / 1000.0, (unsigned long)st.highWater, vEnd,
                crcHex(lastRunWholeCrc).c_str());
  // Upload the new run if Wi-Fi is around; not after a low-battery or SD stop, nor before sleep.
  syncAfterRun = (reason == STOP_BUTTON || reason == STOP_SERIAL || reason == STOP_MAX_DURATION);
}

// ----------------------------------------------------------------- sleep ---
// Deep sleep with no wake source: only Reset (or a power cycle) wakes the pod.
void goToSleep() {
  if (state == RECORDING) stopRun(STOP_SLEEP);
  Serial.println(F("SLEEP (press Reset to wake)"));
  WiFi.disconnect(true); WiFi.mode(WIFI_OFF);
  pixelWrite(rgbScaled(255, 255, 255));
  delay(400);
  pixelWrite(0);
  if (sdReady) SD.end();
  digitalWrite(PIN_LED, LOW);
  digitalWrite(PIN_STEMMA_POWER, LOW);           // IMU and NeoPixel off
  gpio_hold_en((gpio_num_t)PIN_STEMMA_POWER);    // keep it off during deep sleep
  gpio_hold_en((gpio_num_t)PIN_LED);
  Serial.flush();
  delay(50);
  esp_deep_sleep_start();
}

// ---------------------------------------------------------------- Wi-Fi ---
// Polled while the pod is busy with Wi-Fi: keeps the LEDs alive, answers serial with
// "ERR busy_syncing", and records a button press. Returns true if the user wants out.
void pollSerialBusy();
bool busyAbort() {
  updateLed();
  pollSerialBusy();
  int press = pollButton();
  if (press == 1) pendingStart = true;
  if (press == 2) pendingSleep = true;
  return pendingStart || pendingSleep;
}

// File stream for HTTPClient that ends the upload early when the user presses the button.
class AbortableFile : public Stream {
 public:
  explicit AbortableFile(File &file) : f(file) {}
  int available() override { return busyAbort() ? -1 : f.available(); }
  int read() override { return f.read(); }
  int peek() override { return f.peek(); }
  size_t readBytes(char *buf, size_t n) override { return f.read((uint8_t *)buf, n); }
  size_t write(uint8_t) override { return 0; }
 private:
  File &f;
};

#if HAVE_SECRETS
struct WifiNet { const char *ssid, *pass; };
const WifiNet WIFI_NETS[] = {
  { WIFI_SSID, WIFI_PASSWORD },
#if defined(WIFI_SSID2) && defined(WIFI_PASSWORD2)
  { WIFI_SSID2, WIFI_PASSWORD2 },
#endif
};
const int WIFI_NET_COUNT = sizeof(WIFI_NETS) / sizeof(WIFI_NETS[0]);

// Scan, join the strongest known network, all within WIFI_ATTEMPT_MS.
// Returns "" when connected, else a short reason for SYNCLOG.
const char *wifiConnect(uint32_t &elapsedMs, int &rssiSeen) {
  uint32_t t0 = millis();
  rssiSeen = 0;
  WiFi.mode(WIFI_STA);
  WiFi.disconnect();
  WiFi.scanNetworks(true, false, false, 120);     // async, active, 120 ms per channel
  int n = WIFI_SCAN_RUNNING;
  while ((n = WiFi.scanComplete()) == WIFI_SCAN_RUNNING) {
    if (busyAbort()) { elapsedMs = millis() - t0; return "aborted"; }
    if (millis() - t0 > WIFI_ATTEMPT_MS) { elapsedMs = millis() - t0; return "scan_timeout"; }
    delay(20);
  }
  int best = -1, bestNet = -1;
  for (int i = 0; i < n; i++)
    for (int k = 0; k < WIFI_NET_COUNT; k++)
      if (WiFi.SSID(i) == WIFI_NETS[k].ssid && (best < 0 || WiFi.RSSI(i) > WiFi.RSSI(best))) { best = i; bestNet = k; }
  if (best < 0) { WiFi.scanDelete(); elapsedMs = millis() - t0; return n < 0 ? "scan_failed" : "no_known_network"; }
  rssiSeen = WiFi.RSSI(best);
  uint8_t bssid[6]; memcpy(bssid, WiFi.BSSID(best), 6);
  int32_t channel = WiFi.channel(best);
  WiFi.scanDelete();
  Serial.printf("WIFI joining %s rssi=%d\n", WIFI_NETS[bestNet].ssid, rssiSeen);
  WiFi.begin(WIFI_NETS[bestNet].ssid, WIFI_NETS[bestNet].pass, channel, bssid);
  while (WiFi.status() != WL_CONNECTED) {
    if (busyAbort()) { elapsedMs = millis() - t0; return "aborted"; }
    if (millis() - t0 > WIFI_ATTEMPT_MS) { elapsedMs = millis() - t0; return "connect_timeout"; }
    delay(20);
  }
  elapsedMs = millis() - t0;
  return "";
}

// Uploads one file by HTTP PUT (docs/contracts/upload.md). Returns true if confirmed.
bool uploadFile(const char *name, size_t size) {
  String path = String(RUN_DIR) + "/" + name;
  bool aborted = false;
  uint32_t crc = (strcmp(name, lastRunCrcName) == 0) ? lastRunWholeCrc : fileCrc(path.c_str(), busyAbort, &aborted);
  if (aborted) { syncLog(name, size, "wifi", 0, WiFi.RSSI(), 0, "failed", "aborted"); return false; }

  HTTPClient http;
  http.setTimeout(HTTP_TIMEOUT_MS);
  http.begin(String(RECEIVER_URL) + "/upload/" + podId + "/" + name);
  http.addHeader("Content-Type", "application/octet-stream");
  http.addHeader("X-Pod-Key", POD_API_KEY);
  http.addHeader("X-CRC32", crcHex(crc));
  http.addHeader("X-Pod-Fw", FIRMWARE_VERSION);
  http.addHeader("X-Pod-Rssi", String(WiFi.RSSI()));
  http.addHeader("X-Pod-Vbat", String(readVbat(), 3));
  File f = SD.open(path, FILE_READ);
  AbortableFile body(f);
  uint32_t u0 = millis();
  int code = http.sendRequest("PUT", &body, size);
  String resp = code > 0 ? http.getString() : String("");
  uint32_t ms = millis() - u0;
  f.close();
  http.end();

  bool confirmed = (code == 200) && resp.indexOf(crcHex(crc)) >= 0;
  if (confirmed) markSynced(name, crc);
  const char *detail = confirmed ? "" : (pendingStart || pendingSleep) ? "aborted" : code < 0 ? "http_error" : "rejected";
  syncLog(name, size, "wifi", ms, WiFi.RSSI(), code, confirmed ? "synced" : "failed", detail);
  Serial.printf("UPLOAD %s bytes=%u ms=%lu kbps=%.1f rssi=%d http=%d %s\n", name, (unsigned)size,
                (unsigned long)ms, ms ? size / 1024.0 / (ms / 1000.0) : 0, WiFi.RSSI(), code,
                confirmed ? "synced" : "NOT_SYNCED");
  return confirmed;
}
#endif

// One Wi-Fi session: connect (bounded), set the clock, upload unsynced files, radio off.
// why: "wake", "after_run" or "serial". includeTests: also upload TESTnnnn.BIN (T5).
void wifiSession(const char *why, bool includeTests) {
#if !HAVE_SECRETS
  if (strcmp(why, "serial") == 0)
    Serial.println(F("ERR no_secrets (copy firmware/secrets.h.example to firmware/pod_logger/secrets.h)"));
  return;
#else
  if (state != IDLE && state != FAULT) return;
  PodState before = state;
  state = SYNCING;
  pendingStart = pendingSleep = false;
  Serial.printf("WIFI start (%s)\n", why);

  uint32_t connectMs = 0; int rssi = 0;
  const char *fail = wifiConnect(connectMs, rssi);
  if (*fail) {
    Serial.printf("WIFI none (%s) after %lu ms\n", fail, (unsigned long)connectMs);
    char detail[48]; snprintf(detail, sizeof(detail), "%s %s", why, fail);
    syncLog("-", 0, "wifi", connectMs, rssi, 0, "failed", detail);
    WiFi.disconnect(true); WiFi.mode(WIFI_OFF);
    state = before == FAULT ? FAULT : IDLE;
    return;
  }
  Serial.printf("WIFI connected ip=%s rssi=%d connect_ms=%lu\n", WiFi.localIP().toString().c_str(),
                WiFi.RSSI(), (unsigned long)connectMs);

  // Clock: always refresh at a session; the callback records when NTP answered.
  uint32_t syncsBefore = ntpSyncCount;
  configTime(0, 0, "pool.ntp.org", "time.google.com");
  uint32_t n0 = millis();
  while (ntpSyncCount == syncsBefore && millis() - n0 < NTP_TIMEOUT_MS && !busyAbort()) delay(20);
  bool ntpOk = ntpSyncCount != syncsBefore;
  esp_sntp_stop();
  Serial.printf("WIFI clock %s\n", ntpOk ? "set" : clockUnix() ? "kept" : "not_set");
  char detail[48];
  snprintf(detail, sizeof(detail), "%s connect_ms=%lu ntp=%s", why, (unsigned long)connectMs, ntpOk ? "ok" : "fail");
  syncLog("-", 0, "wifi", connectMs, WiFi.RSSI(), 0, "connected", detail);

  uint16_t ok = 0, failed = 0;
  if (sdReady) {
    // Collect names first: an upload must not run while the directory is open.
    const int MAXF = 64;
    static char names[MAXF][16]; static uint32_t sizes[MAXF];
    int count = 0;
    File dir = SD.open(RUN_DIR);
    for (File e = dir ? dir.openNextFile() : File(); e && count < MAXF; e = dir.openNextFile()) {
      const char *nm = e.name();
      if ((isRealRun(nm) || (includeTests && isRunFile(nm))) && !isSynced(nm)) {
        strncpy(names[count], nm, 15); names[count][15] = 0; sizes[count] = e.size(); count++;
      }
      e.close();
    }
    if (dir) dir.close();
    for (int i = 0; i < count && !pendingStart && !pendingSleep; i++)
      uploadFile(names[i], sizes[i]) ? ok++ : failed++;
  }
  WiFi.disconnect(true);
  WiFi.mode(WIFI_OFF);
  state = before == FAULT ? FAULT : IDLE;
  Serial.printf("WIFI done uploaded=%u failed=%u%s\n", ok, failed,
                pendingStart ? " (cancelled: start)" : pendingSleep ? " (cancelled: sleep)" : "");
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

// Legacy whole-file transfer (v0.1 scripts). Protocol: "DATA NAME SIZE\n", SIZE raw bytes,
// "CRC xxxxxxxx\n". Can lose bytes silently on USB (worklog 15 Nov); use "blk".
void cmdGet(const String &name) {
  String path = String(RUN_DIR) + "/" + name;
  File f = SD.open(path, FILE_READ);
  if (!isRunFile(name.c_str()) || !f) { Serial.print(F("ERR no_such_file ")); Serial.println(name); return; }
  size_t size = f.size();
  Serial.setTxTimeoutMs(2000);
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
uint32_t blkLastOff = 0, blkNextOff = 0, blkCrcBefore = 0, blkCrcAfter = 0, blkStartMs = 0;
bool blkChainOk = false;

void cmdBlk(const String &arg) {
  int s1 = arg.indexOf(' '), s2 = arg.indexOf(' ', s1 + 1);
  if (s1 <= 0 || s2 <= s1) { Serial.println(F("ERR usage: blk NAME OFFSET LEN")); return; }
  String name = arg.substring(0, s1);
  uint32_t off = (uint32_t)strtoul(arg.substring(s1 + 1, s2).c_str(), nullptr, 10);
  uint32_t len = (uint32_t)strtoul(arg.substring(s2 + 1).c_str(), nullptr, 10);
  if (len > BLK_MAX) len = BLK_MAX;
  File f = SD.open(String(RUN_DIR) + "/" + name, FILE_READ);
  if (!(isRunFile(name.c_str()) || isLogFile(name.c_str())) || !f) {
    if (f) f.close();
    Serial.print(F("ERR no_such_file ")); Serial.println(name); return;
  }
  uint32_t size = f.size();
  uint32_t n = (off >= size) ? 0 : min(len, size - off);
  static uint8_t buf[BLK_MAX];
  if (n && (!f.seek(off) || f.read(buf, n) != (int)n)) { f.close(); Serial.println(F("ERR sd_read")); return; }
  f.close();
  uint32_t crc = crcUpdate(0, buf, n);
  if (off == 0) blkStartMs = millis();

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

// "size NAME" -> "SIZE NAME BYTES" (or "SIZE NAME -1" if absent); for downloading logs.
void cmdSize(const String &name) {
  long size = -1;
  if (isRunFile(name.c_str()) || isLogFile(name.c_str())) {
    File f = SD.open(String(RUN_DIR) + "/" + name, FILE_READ);
    if (f) { size = (long)f.size(); f.close(); }
  }
  Serial.printf("SIZE %s %ld\n", name.c_str(), size);
}

void cmdAck(const String &name, const String &crcText) {
  String path = String(RUN_DIR) + "/" + name;
  uint32_t crc = (name == lastGetName) ? lastGetCrc : fileCrc(path.c_str());
  File f = SD.open(path, FILE_READ);
  uint32_t size = f ? f.size() : 0;
  if (f) f.close();
  uint32_t ms = (name == blkName) ? millis() - blkStartMs : 0;   // first block to ack
  if (crcText.equalsIgnoreCase(crcHex(crc))) {
    if (!isSynced(name.c_str())) markSynced(name.c_str(), crc);
    syncLog(name.c_str(), size, "usb", ms, 0, 0, "synced", "");
    Serial.print(F("SYNCED ")); Serial.println(name);
  } else {
    syncLog(name.c_str(), size, "usb", ms, 0, 0, "failed", "crc_mismatch");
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
  Serial.printf("STATUS state=%s pod=%s foot=%c fw=\"%s\" imu=%d sd=%d vbat=%.3f files=%u unsynced=%u "
                "clock=%s ntp_age_s=%u wifi_config=%d",
                s, podId, podFoot, FIRMWARE_VERSION, imuReady, sdReady, v, total, unsynced,
                clockUnix() ? "ntp" : "unset", ntpAgeS(), HAVE_SECRETS);
  Serial.printf(" reset=%s uptime_s=%lu", resetReasonName(), (unsigned long)(millis() / 1000));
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
  if (!f) { Serial.printf("ERR cannot_create %s (SD writes failing; try sdcheck)\n", name); return; }
  static uint8_t buf[4096];
  for (size_t i = 0; i < sizeof(buf); i++) buf[i] = (uint8_t)(i * 7 + 3);
  uint32_t t0 = millis();
  uint32_t written = 0;
  for (int i = 0; i < mb * 256; i++) {
    size_t w = f.write(buf, sizeof(buf));
    written += w;
    if (w != sizeof(buf)) break;
    if ((i & 63) == 0) updateLed();
  }
  f.close();
  Serial.printf("%s %s bytes=%lu write_ms=%lu\n", written == (uint32_t)mb * 1048576UL ? "DUMMY" : "ERR short_write",
                name, (unsigned long)written, (unsigned long)(millis() - t0));
}

// Raw SD test, bypassing the file system: writes a pattern to the card's last sector,
// reads it back, then restores the original contents. Tells a damaged file system
// (raw test passes) from a card or wiring fault (raw test fails). Added 16 Nov.
void cmdSdCheck() {
  if (!sdReady) sdReady = mountSD();
  if (!sdReady) { Serial.println(F("SDCHECK mount=fail (no answer from the SD chip: wiring or power)")); return; }
  uint32_t sector = (uint32_t)SD.numSectors() - 1;
  static uint8_t orig[512], test[512], back[512];
  bool r1 = SD.readRAW(orig, sector);
  for (int i = 0; i < 512; i++) test[i] = (uint8_t)(i * 13 + 5);
  bool w = r1 && SD.writeRAW(test, sector);
  bool r2 = w && SD.readRAW(back, sector);
  bool match = r2 && memcmp(test, back, 512) == 0;
  bool restored = w && SD.writeRAW(orig, sector);
  uint64_t used = SD.usedBytes(), total = SD.totalBytes();
  Serial.printf("SDCHECK mount=ok type=%d sectors=%lu raw_read=%s raw_write=%s read_back=%s restored=%s fs_used_mb=%.1f fs_total_mb=%.1f\n",
                (int)SD.cardType(), (unsigned long)(sector + 1), r1 ? "ok" : "fail", w ? "ok" : "fail",
                match ? "match" : "MISMATCH", restored ? "ok" : "fail", used / 1048576.0, total / 1048576.0);
}

// Writes a 1 MB file in 4 KB blocks (as a run does), reads it back and compares every
// block, then deletes it. Each block carries its own index so a misplaced block is caught.
// The acceptance test for an SD board and its wiring (added 18 Nov).
// "sdtest [WRITE_CHUNK READ_CHUNK]": chunk sizes 512, 1024, 2048 or 4096 bytes (default
// 4096 4096, as a run writes). Comparing e.g. "sdtest 4096 512" with "sdtest 512 4096"
// tells whether large writes or large reads fail (multi-block SD commands).
void cmdSdTest(const String &arg) {
  int sp = arg.indexOf(' ');
  int wChunk = arg.length() ? arg.substring(0, sp < 0 ? arg.length() : sp).toInt() : 4096;
  int rChunk = sp > 0 ? arg.substring(sp + 1).toInt() : wChunk;
  bool okSize = true;
  for (int c : {wChunk, rChunk}) okSize = okSize && (c == 512 || c == 1024 || c == 2048 || c == 4096);
  if (!okSize) { Serial.println(F("ERR usage: sdtest [512|1024|2048|4096 512|1024|2048|4096]")); return; }
  if (!sdReady) sdReady = mountSD();
  if (!sdReady) { Serial.println(F("SDTEST mount=fail")); return; }
  const char *path = RUN_DIR "/SDTEST.TMP";
  const int BLOCKS = 256;
  static uint8_t wbuf[4096], rbuf[4096];
  SD.remove(path);
  File f = SD.open(path, FILE_WRITE);
  if (!f) { Serial.println(F("SDTEST create=fail")); return; }
  uint32_t t0 = millis(), shortWrites = 0;
  for (int b = 0; b < BLOCKS; b++) {
    for (int i = 0; i < 4096; i++) wbuf[i] = (uint8_t)(i * 7 + b * 13 + 3);
    memcpy(wbuf, &b, sizeof(b));
    for (int o = 0; o < 4096; o += wChunk)
      if (f.write(wbuf + o, wChunk) != (size_t)wChunk) shortWrites++;
    if ((b & 31) == 0) updateLed();
  }
  f.close();
  uint32_t writeMs = millis() - t0;
  f = SD.open(path, FILE_READ);
  uint32_t t1 = millis(), readErrors = 0, mismatches = 0;
  int firstBad = -1;
  for (int b = 0; f && b < BLOCKS; b++) {
    bool rok = true;
    for (int o = 0; o < 4096; o += rChunk)
      if (f.read(rbuf + o, rChunk) != (int)rChunk) rok = false;
    if (!rok) { readErrors++; if (firstBad < 0) firstBad = b; continue; }
    for (int i = 0; i < 4096; i++) wbuf[i] = (uint8_t)(i * 7 + b * 13 + 3);
    memcpy(wbuf, &b, sizeof(b));
    if (memcmp(wbuf, rbuf, sizeof(rbuf)) != 0) { mismatches++; if (firstBad < 0) firstBad = b; }
    if ((b & 31) == 0) updateLed();
  }
  bool opened = (bool)f;
  if (f) f.close();
  uint32_t readMs = millis() - t1;
  SD.remove(path);
  bool pass = opened && !shortWrites && !readErrors && !mismatches;
  Serial.printf("SDTEST %s write_chunk=%d read_chunk=%d spi_hz=%lu bytes=%d write_ms=%lu read_ms=%lu first_bad_block=%d "
                "short_writes=%lu read_errors=%lu mismatched_blocks=%lu%s\n",
                pass ? "PASS" : "FAIL", wChunk, rChunk, (unsigned long)SD_SPI_HZ, BLOCKS * 4096, (unsigned long)writeMs,
                (unsigned long)readMs, firstBad, (unsigned long)shortWrites, (unsigned long)readErrors,
                (unsigned long)mismatches, opened ? "" : " (reopen failed)");
}

// Rebuilds the file system on the SD chip. ERASES every file on it. Only with "format YES".
void cmdFormat(const String &confirm) {
  if (confirm != "YES") {
    Serial.println(F("ERR type: format YES (ERASES ALL FILES on the SD chip; copy them first)"));
    return;
  }
  if (!sdReady) sdReady = mountSD();
  if (!sdReady) { Serial.println(F("ERR format: SD chip does not answer")); return; }
  static uint8_t zero[512];
  memset(zero, 0, sizeof(zero));
  if (!SD.writeRAW(zero, 0)) { Serial.println(F("ERR format: raw write to sector 0 failed (card or wiring)")); return; }
  SD.end();
  delay(100);
  // With sector 0 cleared there is no file system, so the library builds a new one.
  sdReady = SD.begin(PIN_SD_CS, SPI, SD_SPI_HZ, "/sd", 5, true);
  if (sdReady && !SD.exists(RUN_DIR)) SD.mkdir(RUN_DIR);
  lastGetName[0] = 0; blkName[0] = 0; lastRunCrcName[0] = 0;
  Serial.printf("FORMAT %s total_mb=%.1f\n", sdReady ? "ok" : "FAILED", sdReady ? SD.totalBytes() / 1048576.0 : 0.0);
  if (sdReady && state == FAULT) state = IDLE;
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

  if (cmd == "stop") { if (state == RECORDING) stopRun(STOP_SERIAL); else Serial.println(F("ERR not_recording")); return; }
  if (cmd == "status") { cmdStatus(); return; }
  if (cmd == "sleep") { goToSleep(); return; }
  if (state == RECORDING) { Serial.println(F("ERR busy_recording (only status, stop and sleep work during a run)")); return; }
  if (state == FAULT && cmd != "help") { state = IDLE; }   // any command clears a fault indication

  if (cmd == "help" || cmd == "h") {
    Serial.println(F(FIRMWARE_VERSION));
    Serial.println(F("Commands: status | list | blk NAME OFF LEN | get NAME | ack NAME CRC | start | stop | wifi | sleep"));
    Serial.println(F("          size NAME | setid NAME | setfoot R|L|U | mkdummy MB | delete-synced YES"));
    Serial.println(F("          sdcheck | sdtest [WCHUNK RCHUNK] | format YES (erases the SD chip)"));
    Serial.println(F("Button: short press start/stop a run; hold 3 s for deep sleep. Reset wakes."));
  }
  else if (cmd == "list")  cmdList();
  else if (cmd == "blk")   cmdBlk(arg);
  else if (cmd == "size")  cmdSize(arg);
  else if (cmd == "get")   cmdGet(arg);
  else if (cmd == "ack")   { int s2 = arg.indexOf(' '); cmdAck(arg.substring(0, s2), arg.substring(s2 + 1)); }
  else if (cmd == "start") startRun();
  else if (cmd == "wifi")  wifiSession("serial", true);
  else if (cmd == "setid") cmdSetId(arg);
  else if (cmd == "setfoot") cmdSetFoot(arg);
  else if (cmd == "mkdummy") cmdMakeDummy(arg.toInt());
  else if (cmd == "delete-synced") cmdDeleteSynced(arg);
  else if (cmd == "sdcheck") cmdSdCheck();
  else if (cmd == "sdtest")  cmdSdTest(arg);
  else if (cmd == "format")  cmdFormat(arg);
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

// While Wi-Fi is busy, every command gets a quick "busy" reply (the copy script waits).
void pollSerialBusy() {
  static bool midLine = false;
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') { if (midLine) Serial.println(F("ERR busy_syncing")); midLine = false; }
    else if (c != '\r') midLine = true;
  }
}

// ------------------------------------------------------------ setup/loop ---
void setup() {
  gpio_hold_dis((gpio_num_t)PIN_STEMMA_POWER);   // released after deep sleep
  gpio_hold_dis((gpio_num_t)PIN_LED);
  Serial.begin(SERIAL_BAUD);
  pinMode(PIN_LED, OUTPUT);
  pinMode(PIN_BUTTON, INPUT_PULLUP);
  pinMode(PIN_STEMMA_POWER, OUTPUT);
  digitalWrite(PIN_STEMMA_POWER, HIGH);
  pixelPowered = true;
  delay(POWER_SETTLE_MS);
  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);
  Wire.setClock(I2C_HZ);
  crcInit();
  WiFi.mode(WIFI_OFF);
  sntp_set_time_sync_notification_cb(onNtpSync);
  loadIdentity();

  imuReady = setupImu();
  sdReady = mountSD();
  gaugeReady = gauge.begin(&Wire);
  if (gaugeReady) { delay(200); gauge.cellVoltage(); }   // first reading can be 0 V (seen 8 Nov)
  vbatIdle = readVbat();

  xTaskCreate(samplerTaskFn, "sampler", 4096, nullptr, configMAX_PRIORITIES - 2, &samplerTask);
  sampleTimer = timerBegin(1000000);
  timerAttachInterrupt(sampleTimer, &onSampleTick);
  timerStop(sampleTimer);

  if (!imuReady || !sdReady) { state = FAULT; faultReason = !imuReady ? "imu_missing" : "sd_missing"; }
  Serial.printf("BOOT %s pod=%s foot=%c imu=%d sd=%d gauge=%d wifi_config=%d reset=%s\n",
                FIRMWARE_VERSION, podId, podFoot, imuReady, sdReady, gaugeReady, HAVE_SECRETS, resetReasonName());
  syncAtWake = HAVE_SECRETS && sdReady;
}

void loop() {
  pollSerial();
  int press = pollButton();

  if (state == RECORDING) {
    drainRing(false);
    uint32_t now = millis();
    if (now - lastFlushMs >= FLUSH_EVERY_MS) { runFile.flush(); lastFlushMs = now; }
    if (now - lastBattLogMs >= BATT_LOG_EVERY_MS) { battLogLine(); lastBattLogMs = now; }
    if (press == 1)                             stopRun(STOP_BUTTON);
    else if (press == 2)                        goToSleep();          // stops and closes the run first
    else if (lowBattCount >= BATT_STOP_COUNT)   stopRun(STOP_LOW_BATT);
    else if (writeErrors)                       stopRun(STOP_SD_ERROR);
    else if (now - runStartMs >= MAX_RUN_S * 1000UL) stopRun(STOP_MAX_DURATION);
  } else if (state == IDLE || state == FAULT) {
    if (press == 1)      { if (state == FAULT) state = IDLE; startRun(); }
    else if (press == 2) goToSleep();
    else if (syncAtWake || syncAfterRun) {
      const char *why = syncAtWake ? "wake" : "after_run";
      syncAtWake = syncAfterRun = false;
      wifiSession(why, false);
      if (pendingSleep) goToSleep();
      else if (pendingStart) { pendingStart = false; startRun(); }
    }
    static uint32_t lastVbat = 0;
    if (state == IDLE && millis() - lastVbat >= 10000) { lastVbat = millis(); vbatIdle = readVbat(); }
  }
  updateLed();
  delay(1);
}
