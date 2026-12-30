#include "names.h"
const char* first(Shape shape) { return name(shape); }
// Linking fails without the object file.
int answer();
int used = answer();
