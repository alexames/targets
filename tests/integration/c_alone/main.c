#include <stdio.h>

#include "names.h"

/* The compiler cannot know the number, so a sanitizer has something to check. */
int main(int argc, char** argv) {
  (void)argv;
  return puts(name(argc + 2)) < 0;
}
