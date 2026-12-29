#include <cstdio>

#include "header/name.h"
#include "name_txt.h"

const char* only();

int main() {
  std::printf("%s %.*s %s", NAME, static_cast<int>(embedded::name_txt_size),
              reinterpret_cast<const char*>(embedded::name_txt_data), only());
}
