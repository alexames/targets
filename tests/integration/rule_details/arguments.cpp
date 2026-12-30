#include <fstream>
#include <string>
#include <vector>

int main(int argc, char** argv) {
  const std::vector<std::string> expected{"COMMAND", "", "a;b", "NAME", "LITERAL", "WINDOWS"};
  if (std::vector<std::string>(argv + 1, argv + argc) != expected) {
    return 1;
  }
  return std::ifstream("release.txt").good() ? 0 : 2;
}
