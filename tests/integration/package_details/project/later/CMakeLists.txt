# This finds a package in another way than finding/ does.
project(Later VERSION 1.0 LANGUAGES CXX)
targets_configure(DEPENDENCIES "format 2.1 CONFIG COMPONENTS core extra")
cpp_library(TARGET Spread ${places} SOURCES PUBLIC Spread.h PRIVATE Spread.cpp
  DEPENDENCIES PUBLIC format::core)
targets_package(NAME Later LIBRARIES Spread)
