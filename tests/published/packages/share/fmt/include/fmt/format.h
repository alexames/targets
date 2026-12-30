#pragma once

#include <initializer_list>
#include <string>

namespace fmt {

// Replaces each {} by the next value, which has to be a string.
template <typename... Values>
std::string format(std::string text, const Values&... values) {
  for (const std::string& value : std::initializer_list<std::string>{values...}) {
    text.replace(text.find("{}"), 2, value);
  }
  return text;
}

}  // namespace fmt
