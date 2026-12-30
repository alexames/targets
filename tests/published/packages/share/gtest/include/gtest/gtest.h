#pragma once

#include <iostream>
#include <string>
#include <vector>

namespace testing {

struct Case {
  std::string suite;
  std::string name;
  void (*run)(bool& failed);
};

inline std::vector<Case>& cases() {
  static std::vector<Case> all;
  return all;
}

struct Registration {
  Registration(const char* suite, const char* name, void (*run)(bool&)) {
    cases().push_back({suite, name, run});
  }
};

}  // namespace testing

#define TEST(suite, name)                                                                  \
  static void suite##_##name([[maybe_unused]] bool& failed);                               \
  static testing::Registration suite##_##name##_registration(#suite, #name, suite##_##name); \
  static void suite##_##name([[maybe_unused]] bool& failed)

#define EXPECT_EQ(actual, expected)                                      \
  if (!((actual) == (expected))) {                                       \
    std::cout << __FILE__ << ':' << __LINE__ << ": " << (actual) << '\n'; \
    failed = true;                                                       \
  }
