#pragma once

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>

namespace agon::extender::firmware_status {

constexpr unsigned maximum = 96;
constexpr unsigned minimumEnvelope = 20;  // Existing EMOS ext.sdlink header floor.

constexpr unsigned recordSize(uint8_t kind) noexcept {
  switch (kind) {
    case 1:
    case 3: return 20;
    case 2: return 16;
    case 5: return 96;
    default: return 0;
  }
}

struct Mailbox {
  std::array<uint8_t, maximum> bytes{};
  unsigned size{};

  bool publish(const uint8_t *record, unsigned length) noexcept {
    if (length < minimumEnvelope || length > maximum || record[0] != 'O' ||
        record[1] != 'F' || record[2] != 1 ||
        std::all_of(record + 4, record + 12, [](uint8_t byte) { return byte == 0; }))
      return false;
    const unsigned logical = recordSize(record[3]);
    if (!logical || length != std::max(logical, minimumEnvelope) ||
        std::any_of(record + logical, record + length, [](uint8_t byte) { return byte != 0; }))
      return false;
    std::copy_n(record, logical, bytes.begin());
    size = logical;
    return true;
  }
};

// The Legacy UART owner publishes; the network task reads a synchronized copy.
void receive(const uint8_t *record, unsigned length) noexcept;

}  // namespace agon::extender::firmware_status
