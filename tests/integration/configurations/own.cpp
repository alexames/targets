#include <cstdio>

#include "header/name.h"
#include "name_txt.h"

const char* only();
#ifdef NDEBUG
void in_Release();
#define IN_THIS in_Release
#else
void in_Debug();
#define IN_THIS in_Debug
#endif

int main() {
  IN_THIS();
  std::printf("%s %.*s %s", NAME, static_cast<int>(embedded::name_txt_size),
              reinterpret_cast<const char*>(embedded::name_txt_data), only());
}
