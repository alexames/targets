#include "kind.h"
#include <cstdlib>

#ifndef NDEBUG
#include "mixed/trace.h"
#include "only.h"
#include "part/made.h"
void objects();
void only_debug();
#define CALL objects(), only_debug(), std::puts(FIRST MADE TRACE ONLY CLOSE KIND)
#else
void only_release();
void more();
#define CALL only_release(), more(), std::exit(sizeof(CLOSE) != 7)
#endif

int main() { CALL; }
