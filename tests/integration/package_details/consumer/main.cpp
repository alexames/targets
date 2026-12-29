#include <Above.h>
#include <Alone.h>
#include <Common.h>
#include <Effects.h>
#include <Guessed.h>
#include <Inner.h>
#include <Listed.h>
#include <Lonely.h>
#include <Middle.h>
#include <Moved.h>
#include <Native.h>
#include <Needy.h>
#include <Plain.h>
#include <Renamed.h>
#include <Spread.h>
#include <Varying.h>
#include <Wide.h>
#include <config.h>
#include <solo.h>
#include <value.h>

#if !HAS_CORE || !HAS_WIDE || !HAS_SQUEEZE || !HAS_PRESSED
#error The packages that Needy needs are missing.
#endif

int main() {
  const int sum = Above() + Alone() + Common() + Effects() + Guessed() + Listed() + Lonely() + Needy() + Plain() +
                  Varying() + solo();
  const int more = Inner() + Middle() + Moved() + Native() + Renamed() + Spread() + Wide();
  return sum == 11 && more == 7 && CONFIG == 2 && VALUE == 2 ? 0 : 1;
}
