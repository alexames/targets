#include <cstring>
#include <iostream>

#include "color.h"
#include "shape.h"

int main() {
  std::cout << name(Color::Green) << ' ' << name(Shape::Square) << '\n';
  return std::strcmp(name(Color::Green), "Green") == 0 ? 0 : 1;
}
