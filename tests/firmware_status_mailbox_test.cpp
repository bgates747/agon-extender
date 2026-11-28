#include "extender/network/firmware_status.hpp"

#include <cassert>

int main() {
  using agon::extender::firmware_status::Mailbox;
  Mailbox mailbox;
  std::array<uint8_t, 20> terminal{'O', 'F', 1, 2, 7};
  terminal[14] = 1;  // Slot.
  terminal[15] = 1;  // Reboot intended.
  assert(mailbox.publish(terminal.data(), terminal.size()));
  assert(mailbox.size == 16 && mailbox.bytes[14] == 1);

  terminal[16] = 1;
  assert(!mailbox.publish(terminal.data(), terminal.size()));
  assert(!mailbox.publish(terminal.data(), 16));
  terminal[16] = 0;
  terminal[4] = 0;
  assert(!mailbox.publish(terminal.data(), terminal.size()));
  terminal[4] = 7;
  terminal[0] = 'S';
  terminal[1] = 'D';
  assert(!mailbox.publish(terminal.data(), terminal.size()));
  assert(mailbox.size == 16 && mailbox.bytes[4] == 7);

  std::array<uint8_t, 96> snapshot{'O', 'F', 1, 5, 8};
  snapshot.back() = 0xab;
  assert(mailbox.publish(snapshot.data(), snapshot.size()));
  assert(mailbox.size == 96 && mailbox.bytes.back() == 0xab);
  assert(!mailbox.publish(snapshot.data(), snapshot.size() - 1));
}
