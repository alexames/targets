#include "library.h"

#include <string>

#include "build_info.h"
#include "external.h"
#include "generated.h"
#include "made.h"

namespace {
struct Local {
  virtual ~Local() {}
  std::string text = "text";
};
}  // namespace

const char* library() { return Local().text.empty() ? "" : __FILE__; }
const char* included(int number) {
  const char* names[] = {generated(), made(), build_info(), external()};
  return names[number];
}
