#include "glue.h"
#include "math/math.h"
#include "secret.h"
int main() { return twice(secret()) + glue() == 1200 ? 0 : 1; }
