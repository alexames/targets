# Each project() starts a package with a version of its own.
project(First VERSION 1.0 LANGUAGES CXX)
cpp_library(TARGET Alone ${places} INSTALL SOURCES PUBLIC Alone.h PRIVATE Alone.cpp)
project(Second VERSION 2.0 LANGUAGES CXX)
# The first of these export sets needs the second one.
cpp_library(TARGET Above ${places} EXPORT Upper SOURCES PUBLIC Above.h PRIVATE Above.cpp
  DEPENDENCIES PUBLIC Below)
cpp_library(TARGET Below ${places} EXPORT Lower SOURCES PUBLIC Below.h PRIVATE Below.cpp)
