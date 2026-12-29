# What the users of a library have to find depends on how its directory has found it.
project(Finding VERSION 1.0 LANGUAGES CXX)
targets_configure(DEPENDENCIES "format 2 CONFIG COMPONENTS core")
add_subdirectory(third_party)
add_subdirectory(wide)
add_subdirectory(middle)
add_subdirectory(inside)
add_subdirectory(parts)
add_subdirectory(nested)
add_subdirectory(listing)
add_subdirectory(module)
cpp_library(TARGET Renamed ${places} SOURCES PUBLIC Renamed.h PRIVATE Renamed.cpp
  DEPENDENCIES PUBLIC format::core Pressed::pressed)
targets_package(NAME Finding LIBRARIES Renamed Wide Hiding)
