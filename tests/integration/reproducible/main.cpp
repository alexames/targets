#include <cstdio>

#include "library.h"

const char* shared();
const char* sharedIncluded();

int main() {
  std::printf("%s\n%s\n%s\n%s\n", library(), included(), shared(), sharedIncluded());
}
