#include <iostream>
#include <string>

int main(int argc, char** argv) {
  if (argc > 1 && std::string(argv[1]) == "--gtest_list_tests") {
    std::cout << "One.\n  " << NAME << "\n";
  }
  return 0;
}
