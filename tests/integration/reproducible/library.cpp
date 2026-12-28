#include "library.h"

#include <string>

#include "generated.h"

namespace {
struct Local {
  virtual ~Local() {}
  std::string text = "text";
};
}  // namespace

const char* library() { return Local().text.empty() ? "" : __FILE__; }
const char* included() { return generated(); }
