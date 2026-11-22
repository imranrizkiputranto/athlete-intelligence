// log_format.h: binary run-file format written by the pod (version 3).
//
// File = one 64-byte LogHeader, then N 16-byte Records, then (new in v3) one
// 64-byte LogFooter written when the run stops normally. Little-endian.
// Specification: docs/contracts/pod-data-file.md (section 4). The Python decoder
// (analysis/runpod/decode.py) mirrors this and also reads v1 and v2 files.
// Bump `version` if anything here changes.
//
// Written by Claude Code (AI), 2026-11-08; v3 2026-11-15.

#pragma once
#include <stdint.h>

// One logged sample: raw IMU counts plus a microsecond timestamp.
// t_us is micros() and wraps every 2^32 us (about 71.6 min); the decoder unwraps it.
struct __attribute__((packed)) Record {
  uint32_t t_us;        // micros() when the read started
  int16_t  gyro[3];     // raw counts x y z; x gyroUdpsPerLsb / 1e6 = deg/s
  int16_t  accel[3];    // raw counts x y z; x accelUgPerLsb / 1e6 = g
};

// 64-byte header (version 3).
struct __attribute__((packed)) LogHeader {
  char     magic[4];          //  0 "RPOD"
  uint16_t version;           //  4 3
  uint16_t recordBytes;       //  6 16
  uint16_t sampleHz;          //  8 target sampling rate
  uint16_t imuOdrHzX10;       // 10 IMU output data rate x 10 (8330 = 833 Hz)
  uint16_t accelUgPerLsb;     // 12 488 at +-16 g
  uint16_t runNumber;         // 14 n in RUNnnnn.BIN
  uint32_t gyroUdpsPerLsb;    // 16 70000 at +-2000 dps
  uint32_t startMicros;       // 20 micros() when the file was opened
  uint32_t startUnix;         // 24 UTC seconds at startMicros if the clock was set, else 0
  char     podId[12];         // 28 "pod1" or "pod2", zero padded
  char     foot;              // 40 'R', 'L' or 'U' (not set)
  uint8_t  clockSource;       // 41 0 none, 1 NTP
  uint16_t ntpAgeS;           // 42 seconds since the last NTP sync; 65535 unknown or longer
  uint16_t startUnixMs;       // 44 milliseconds part of the start time (0 to 999)
  char     firmware[18];      // 46 firmware version string, zero padded
};

// 64-byte footer (new in v3), the last block of a normally stopped run.
struct __attribute__((packed)) LogFooter {
  char     magic[8];          //  0 "RPODEND\0"
  uint32_t samples;           //  8 records in this file
  uint32_t missedTicks;       // 12 timer ticks with no sample
  uint32_t ringOverflows;     // 16 samples dropped because the RAM buffer was full
  uint32_t i2cErrors;         // 20 failed IMU reads
  uint32_t writeErrors;       // 24 short SD writes
  uint32_t staleReads;        // 28 reads where the IMU had no new sample
  uint32_t durationMs;        // 32 run length from the device clock
  uint32_t endMicros;         // 36 micros() at stop
  uint32_t maxWriteUs;        // 40 longest single SD write
  uint16_t ringHighWater;     // 44 most records waiting in the buffer at once
  uint16_t vbatStartMv;       // 46 battery at start, mV (0 = no battery reading)
  uint16_t vbatEndMv;         // 48 battery at stop, mV
  uint16_t socStartX10;       // 50 charge at start, % x 10
  uint16_t socEndX10;         // 52 charge at stop, % x 10
  uint8_t  stopReason;        // 54 1 button, 2 low battery, 3 SD error, 4 max duration, 5 serial, 6 sleep
  uint8_t  reserved[5];       // 55 zero
  uint32_t crc32;             // 60 CRC-32 (zlib) of every byte before the footer
};

static_assert(sizeof(Record) == 16, "Record must be 16 bytes");
static_assert(sizeof(LogHeader) == 64, "Header must be 64 bytes");
static_assert(sizeof(LogFooter) == 64, "Footer must be 64 bytes");
