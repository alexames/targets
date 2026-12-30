# The name of format::tool looks like a part of format, but the package lists the right one. A listed
# name does not replace a package that has such a component.
project(Listing VERSION 1.0 LANGUAGES CXX)
find_package(format CONFIG REQUIRED COMPONENTS wide)
find_package(tool CONFIG REQUIRED)
cpp_library(TARGET Listing ${places} SOURCES PUBLIC Listing.h PRIVATE Listing.cpp
  DEPENDENCIES PUBLIC format::tool format::wide)
targets_package(NAME Listing LIBRARIES Listing DEPENDENCIES "tool CONFIG")
