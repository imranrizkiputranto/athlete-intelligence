// log_format.h: binary run-file format written by the pod (version 2).
//
// File = one 64-byte LogHeader, then N 16-byte Records, little-endian.
// The Python decoder (analysis/runpod/decode.py) mirrors this exactly and also
// reads version 1 files from firmware/bench_test. Bump `version` if anything
// here changes.
//
// Written by Claude Code (AI), 2026-11-08. See docs/ai-use.md.

#pragma once
#include <stdint.h>

// One logged sample: raw IMU counts plus a microsecond timestamp.
// t_us is micros() and wraps every 2^32 us (about 71.6 min); the decoder unwraps it.
struct __attribute__((packed)) Record {
  uint32_t t_us;        // micros() when the read started
  int16_t  gyro[3];     // raw counts x y z; x gyroUdpsPerLsb / 1e6 = deg/s
  int16_t  accel[3];    // raw counts x y z; x accelUgPerLsb / 1e6 = g
};

// 64-byte header (version 2).
struct __attribute__((packed)) LogHeader {
  char     magic[4];          // "RPOD"
  uint16_t version;           // 2
  uint16_t recordBytes;       // 16
  uint16_t sampleHz;          // target sampling rate
  uint16_t imuOdrHzX10;       // IMU output data rate x 10 (8330 = 833 Hz)
  uint16_t accelUgPerLsb;     // 488 at +-16 g
  uint16_t runNumber;         // n in RUNnnnn.BIN
  uint32_t gyroUdpsPerLsb;    // 70000 at +-2000 dps
  uint32_t startMicros;       // micros() when the file was opened
  uint32_t startUnix;         // UTC seconds at start if the clock was set by NTP, else 0
  char     podId[12];         // e.g. "pod1-left", zero padded
  char     firmware[24];      // firmware version string, zero padded
};

static_assert(sizeof(Record) == 16, "Record must be 16 bytes");
static_assert(sizeof(LogHeader) == 64, "Header must be 64 bytes");
