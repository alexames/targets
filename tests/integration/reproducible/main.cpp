#include <cstdio>

#include "library.h"

int shared();

int main() { return std::printf("%s\n%s\n", library(), included()) < 0 || shared() == 0; }
