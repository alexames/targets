#include <fstream>
#include <iostream>
#include <string>

#include "hello/greeter.h"

// DATA puts names.txt beside the program, in the build and in the package.
int main() {
  std::ifstream names("names.txt");
  if (!names) {
    std::cerr << "names.txt is missing. Run the program from its own folder.\n";
    return 1;
  }
  for (std::string name; std::getline(names, name);) {
    std::cout << hello::Greet(name) << "\n";
  }
  return 0;
}
