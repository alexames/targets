#pragma once

#include <array>
#include <cstddef>
#include <string>

class RingBuffer {
 public:
  void add(const std::string& entry) { entries_[++count_ % entries_.size()] = entry; }
  const std::string& last() const { return entries_[count_ % entries_.size()]; }

 private:
  std::array<std::string, 4> entries_;
  std::size_t count_ = 0;
};
