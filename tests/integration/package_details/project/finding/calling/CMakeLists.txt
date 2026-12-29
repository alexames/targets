# The calls tell where a target comes from, also if its name looks like another package that is listed.
project(Calling VERSION 1.0 LANGUAGES CXX)
targets_configure(DEPENDENCIES "shelf CONFIG" "reader CONFIG" "tool CONFIG")
cpp_library(TARGET Calling ${places} SOURCES PUBLIC Calling.h PRIVATE Calling.cpp
  DEPENDENCIES PUBLIC Lent::lent format::tool)
targets_package(NAME Calling LIBRARIES Calling DEPENDENCIES "format CONFIG")
