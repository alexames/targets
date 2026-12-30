# These libraries need one that an embedded project of plain CMake installs as its own package.
project(Embedding VERSION 1.0 LANGUAGES CXX)
add_subdirectory(solo)
cpp_library(TARGET Listed ${places} SOURCES PUBLIC Listed.h PRIVATE Listed.cpp
  DEPENDENCIES PUBLIC solo::solo)
targets_package(NAME Embedding LIBRARIES Listed DEPENDENCIES "solo CONFIG")
project(Guessing VERSION 1.0 LANGUAGES CXX)
cpp_library(TARGET Guessed ${places} INSTALL SOURCES PUBLIC Guessed.h PRIVATE Guessed.cpp
  DEPENDENCIES PUBLIC solo::solo)
