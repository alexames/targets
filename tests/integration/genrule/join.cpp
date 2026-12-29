#include <cstdlib>
#include <fstream>
#include <iostream>
#include <string>

int main(int count, char** arguments) {
  std::ofstream out(arguments[1]);
  for (int i = 3; i < count; ++i) {
    std::string name = arguments[i];
    std::ifstream in(name.substr(name.find('=') + 1));
    if (!in) {
      std::cerr << name << ": cannot open\n";
      return 1;
    }
    out << name << '\n' << in.rdbuf();
  }
  std::ofstream(arguments[2]) << count - 3;
  std::ofstream(std::string(std::getenv("LOG")) + "/join", std::ios::app) << "join\n";
}
