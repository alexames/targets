# Two of these packages have the names of components of the third one, which nothing asks
# targets_configure() for.
project(Ends VERSION 1.0 LANGUAGES CXX)
targets_configure(DEPENDENCIES "core CONFIG" "wide CONFIG")
find_package(format CONFIG REQUIRED COMPONENTS wide)
cpp_library(TARGET Ends ${places} SOURCES PUBLIC Ends.h PRIVATE Ends.cpp
  DEPENDENCIES PUBLIC format::core format::wide)
targets_package(NAME Ends LIBRARIES Ends DEPENDENCIES "wide CONFIG")
