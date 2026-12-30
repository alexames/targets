#include <cstdio>

#include "library.h"

const char* shared();
const char* sharedIncluded();
const char* sharedForeign();

int main() {
  std::printf("%s\n", library());
  for (int number = 0; number < 4; ++number) std::printf("%s\n", included(number));
  std::printf("%s\n%s\n%s\n", shared(), sharedIncluded(), sharedForeign());
}
