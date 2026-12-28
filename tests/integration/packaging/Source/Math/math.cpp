#include "math/math.h"
#include "hidden.h"
#ifdef WITH_GLUE
#include "glue.h"
#else
static int glue() { return 1000; }
#endif
int twice(int value) { return glue() == 1000 ? kHiddenFactor * value : 0; }
