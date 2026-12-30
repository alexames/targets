#include "names.h"
#include "numbers.h"

const char* name(int number) { return number * 2 == NUMBER * 2 ? __FILE__ : "another"; }
