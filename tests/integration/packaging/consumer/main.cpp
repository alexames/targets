#include "core/core.h"
#include "math/math.h"
#include "traits/traits.h"
int main() { return core() + twice(kSides) == 40 + kCores ? 0 : 1; }
