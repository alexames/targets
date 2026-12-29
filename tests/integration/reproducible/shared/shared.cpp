#include "foreign.h"
#include "generated.h"

const char* shared() { return __FILE__; }
const char* sharedIncluded() { return generated(); }
const char* sharedForeign() { return foreign(); }
