// log_format.h: binary log file format written by the pod (version 1).
//
// File = one 64-byte LogHeader, then N 16-byte Records, little-endian.
// The Python decoder in analysis/ must mirror this exactly; bump `version`
// if anything here changes.
//
// Written by Claude Code (AI), 2026-11-04. See docs/ai-use.md.

#pragma once
#include <stdint.h>

// One logged sample: raw IMU counts plus a microsecond timestamp.
struct __attribute__((packed)) Record {
  uint32_t t_us;        // micros() when the read started (wraps every ~71.6 min)
  int16_t  gyro[3];     // raw counts x y z; multiply by gyroUdpsPerLsb / 1e6 for deg/s
  int16_t  accel[3];    // raw counts x y z; multiply by accelUgPerLsb / 1e6 for g
};

// 64-byte file header so the analysis code can decode a file without guessing.
struct __attribute__((packed)) LogHeader {
  char     magic[4];          // "RPOD"
  uint16_t version;           // header format version = 1
  uint16_t recordBytes;       // 16
  uint16_t sampleHz;          // target sampling rate
  uint16_t imuOdrHzX10;       // IMU output data rate x 10 (8330 = 833 Hz)
  uint16_t accelUgPerLsb;     // 488 at +-16 g
  uint16_t reserved0;
  uint32_t gyroUdpsPerLsb;    // 70000 at +-2000 dps
  uint32_t startMicros;       // micros() when the file was opened
  char     firmware[40];      // firmware version string, zero padded
};

static_assert(sizeof(Record) == 16, "Record must be 16 bytes");
static_assert(sizeof(LogHeader) == 64, "Header must be 64 bytes");
