#include <iostream>
#include <string>

// CMake writes the list in parts of 50000 characters. This one takes several.
int main(int argc, char** argv) {
  if (argc > 1 && std::string(argv[1]) == "--gtest_list_tests") {
    std::cout << "Suite.\n";
    for (int i = 0; i < 500; ++i) {
      std::cout << "  ACaseWithALongName" << i << "\n";
    }
  }
  return 0;
}
