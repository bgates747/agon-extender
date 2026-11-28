#pragma once

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>

namespace agon::extender::firmware_status {

constexpr uint8_t opcode = 0xf3;
constexpr unsigned maximum = 96;

constexpr unsigned recordSize(uint8_t kind) noexcept {
  switch (kind) {
    case 1:
    case 3: return 20;
    case 2: return 16;
    case 4: return 21;
    case 5: return 96;
    default: return 0;
  }
}

struct Mailbox {
  std::array<uint8_t, maximum> bytes{};
  unsigned size{};

  bool publish(const uint8_t *record, unsigned length) noexcept {
    if (length < 12 || length > maximum || record[0] != 'O' ||
        record[1] != 'F' || record[2] != 1 ||
        length != recordSize(record[3]) ||
        std::all_of(record + 4, record + 12, [](uint8_t byte) { return byte == 0; }))
      return false;
    std::copy_n(record, length, bytes.begin());
    size = length;
    return true;
  }
};

// The Legacy UART owner publishes; the network task reads a synchronized copy.
void receive(const uint8_t *record, unsigned length) noexcept;

}  // namespace agon::extender::firmware_status
