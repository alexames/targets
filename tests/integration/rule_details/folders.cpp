#include "exported.h"
#include "kind.h"
#if defined(NDEBUG) != defined(KIND_Release)
#error "This is the header of another configuration."
#endif
int main() { return 0; }
