#include <fstream>
#include <string>

int main() {
  std::ifstream page("pages/2.txt");
  std::string title;
  std::getline(page, title);
  return title == "Two" ? 0 : 1;
}
