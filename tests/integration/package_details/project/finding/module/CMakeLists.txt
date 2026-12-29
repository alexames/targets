# This project has the module that finds Ours. The package before that uses it as well, but the library
# has nothing to do with that one.
project(OwnModule VERSION 1.0 LANGUAGES CXX)
list(APPEND CMAKE_MODULE_PATH "${CMAKE_CURRENT_SOURCE_DIR}")
targets_configure(DEPENDENCIES "borrower CONFIG" Ours)
cpp_library(TARGET OwnModule ${places} SOURCES PUBLIC OwnModule.h PRIVATE OwnModule.cpp
  DEPENDENCIES PUBLIC Ours::ours)
targets_package(NAME OwnModule LIBRARIES OwnModule DEPENDENCIES Ours)
