#include <iostream>
#include <string>
#include <vector>

// To run a case, CTest adds two arguments of its own in front of those that the rule has.
int main(int argc, char** argv) {
  const std::vector<std::string> given(argv + 1, argv + argc);
  if (!given.empty() && given[0] == "--gtest_list_tests") {
    std::cout << "One.\n  Arguments\n";
    return 0;
  }
#ifdef MORE
  const std::vector<std::string> expected{"EXTRA_ARGS", "", "a;b", "DISCOVERY_MODE"};
#else
  const std::vector<std::string> expected{"EXTRA_ARGS", "DISCOVERY_MODE"};
#endif
  for (const std::string& argument : given) {
    std::cout << "[" << argument << "]\n";
  }
  return given.size() > 2 && std::vector<std::string>(given.begin() + 2, given.end()) == expected ? 0 : 1;
}
