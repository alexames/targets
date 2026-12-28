#include <fstream>
#include <string>

#include "names.h"
#include "suits.h"

std::string first_line(const char* file) {
  std::ifstream stream(file);
  std::string line;
  std::getline(stream, line);
  return line;
}

int main() {
  const bool good = favorite() == std::string("Green") && name(Suits::Spades) == std::string("Spades") &&
                    first_line("report.html") == "<h1>Results</h1>" && first_line("b.bin") == "common";
  return good ? 0 : 1;
}
