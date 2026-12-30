#include "gear.h"
#include "lever/lever.h"

#ifdef _WIN32
__declspec(dllexport)
#endif
int exported() { return 5; }

int main() { return gear() + lever() == 6 ? 0 : 1; }
