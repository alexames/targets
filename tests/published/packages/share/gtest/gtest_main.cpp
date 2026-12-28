#include "gtest/gtest.h"

int main(int argc, char** argv) {
  std::string filter;
  for (int i = 1; i < argc; ++i) {
    const std::string argument = argv[i];
    if (argument == "--gtest_list_tests") {
      for (const auto& test : testing::cases()) {
        std::cout << test.suite << ".\n  " << test.name << '\n';
      }
      return 0;
    }
    if (argument.rfind("--gtest_filter=", 0) == 0) {
      filter = argument.substr(15);
    }
  }
  bool failed = false;
  for (const auto& test : testing::cases()) {
    if (filter.empty() || filter == test.suite + "." + test.name) {
      test.run(failed);
    }
  }
  return failed ? 1 : 0;
}
