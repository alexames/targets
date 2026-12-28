#include <fstream>
#include <iostream>
#include <string>

#include "audio/mixer.h"
#include "options.h"

int main(int argc, char** argv) {
  std::ifstream playlist(file_name(argc, argv));
  std::string title;
  std::getline(playlist, title);
  std::cout << title << ": " << describe(Audio::Vorbis) << '\n';
  return title.empty() ? 1 : 0;
}
