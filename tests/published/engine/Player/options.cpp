#include "options.h"

const char* file_name(int argc, char** argv) { return argc > 1 ? argv[1] : "playlist.txt"; }
