// Is the argument the content of the file beside this program?
#include <fstream>
#include <string>

int main(int, char** arguments) {
  std::string word;
  std::ifstream("word.txt") >> word;
  return word != arguments[1];
}
