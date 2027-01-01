#include "audio/mixer.h"

#include <fmt/format.h>

#include "detail/ring_buffer.h"

const char* device();

std::string describe(Audio format) {
  RingBuffer buffer;
  buffer.add(name(format));
  return fmt::format("{} on {}", buffer.last(), device());
}
