# What this finds is unknown where the project writes its package.
find_package(wheel3 CONFIG REQUIRED)
# Consumers can include <gear/gear.h> and <gear.h>.
cpp_library(TARGET Gear INSTALL
  HEADER_DIR include SOURCES PUBLIC gear/gear.h PRIVATE gear.cpp
  INCLUDES PUBLIC include/gear
  DEPENDENCIES PUBLIC Motor::Motor wheel::wheel)
target_include_directories(Gear SYSTEM PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}/system")
