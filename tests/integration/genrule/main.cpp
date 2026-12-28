#include <fstream>
#include <iostream>
#include <string>
#include "names.h"

static std::string page(const char* path) {
  std::ifstream file(path);
  std::string all, line;
  while (std::getline(file, line)) all += (all.empty() ? "" : " ") + line;
  return all.empty() ? "-" : all;
}

int main() {
  std::cout << name(Color::Red) << ' ' << first(Shape::Round);
  for (const char* path : {"pages/one.txt", "pages/two.txt", "pages/three.txt", "found.txt"})
    std::cout << "; " << page(path);
  std::cout << (std::ifstream("deep/other.txt") ? "; found" : "; lost");
}
