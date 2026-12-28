#include <Above.h>
#include <Alone.h>
#include <Common.h>
#include <Effects.h>
#include <Guessed.h>
#include <Listed.h>
#include <Lonely.h>
#include <Needy.h>
#include <Plain.h>
#include <Varying.h>
#include <config.h>
#include <solo.h>
#include <value.h>

#if !HAS_FORMAT || !HAS_SQUEEZE
#error The packages that Needy needs are missing.
#endif

int main() {
  const int sum = Above() + Alone() + Common() + Effects() + Guessed() + Listed() + Lonely() + Needy() + Plain() +
                  Varying() + solo();
  return sum == 11 && CONFIG == 2 && VALUE == 2 ? 0 : 1;
}
