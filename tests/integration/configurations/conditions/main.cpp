#include "kind.h"

#ifndef NDEBUG
#include "part/made.h"
void objects();
void only_debug();
#define CALL objects(), only_debug(), std::puts(FIRST MADE KIND)
#else
void only_release();
void more();
#define CALL only_release(), more()
#endif

int main() { CALL; }
