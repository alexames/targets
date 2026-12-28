#include <cstdio>

#include "answer.h"

// Print the answer, or write it to a file.
int main(int count, char** arguments) {
  FILE* file = count > 1 ? std::fopen(arguments[1], "w") : stdout;
  if (!file) return 1;
  std::fprintf(file, "%d", answer());
  return count > 1 ? std::fclose(file) : 0;
}
