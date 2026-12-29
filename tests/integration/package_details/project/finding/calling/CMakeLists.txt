# The calls tell where a target comes from, also if its name looks like another package that is listed.
# Only this project has the package bundle. Its users have pieces instead.
project(Calling VERSION 1.0 LANGUAGES CXX)
targets_configure(DEPENDENCIES "shelf CONFIG" "reader CONFIG" "tool CONFIG"
  "bundle CONFIG COMPONENTS small")
cpp_library(TARGET Calling ${places} SOURCES PUBLIC Calling.h PRIVATE Calling.cpp
  DEPENDENCIES PUBLIC Lent::lent format::tool pieces::small pieces::large)
targets_package(NAME Calling LIBRARIES Calling DEPENDENCIES "format CONFIG" "pieces CONFIG")
add_subdirectory(called)
