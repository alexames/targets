#include <fstream>
#include "core/core.h"
#include "math/math.h"
#include "secret.h"
#ifdef WITH_GLUE
#include "glue.h"
#else
static int glue() { return 1000; }
#endif
int main() {
  if (!std::ifstream("greeting.txt") || !std::ifstream("tables/en.txt")) return 1;
  return core() == 29 && twice(4) == 8 && secret() == 100 && glue() == 1000 ? 0 : 2;
}
