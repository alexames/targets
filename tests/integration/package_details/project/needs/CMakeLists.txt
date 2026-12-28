# What the users of a library need, and what only this build needs
project(Needs VERSION 1.0 LANGUAGES CXX)
# The package of logger finds that of format by itself.
targets_configure(DEPENDENCIES "logger CONFIG" "format CONFIG" "tracer CONFIG")
find_package(Squeeze NAMES squeeze-ng CONFIG REQUIRED)
cpp_library(TARGET Needy ${places} INSTALL SOURCES PUBLIC Needy.h PRIVATE Needy.cpp
  DEPENDENCIES
    PUBLIC format::format Squeeze::squeeze
      $<$<BOOL:OFF>:nowhere::nowhere>
      "$<BUILD_INTERFACE:$<$<CONFIG:Debug>:tracer::tracer>>")
cpp_binary(TARGET Logging SOURCES "${CMAKE_SOURCE_DIR}/main.cpp" DEPENDENCIES Needy logger::logger)
# This only adds to what INSTALL declares.
targets_package(NAME Needs COMPATIBILITY ExactVersion DEPENDENCIES "extra-sdk 3 CONFIG")
