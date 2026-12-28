# CMake installs nothing from a directory with EXCLUDE_FROM_ALL, which the package cannot work with.
project(LeftOut VERSION 1.0 LANGUAGES CXX)
add_subdirectory(part EXCLUDE_FROM_ALL)
cpp_library(TARGET Kept ${places} INSTALL SOURCES PUBLIC Kept.h PRIVATE Kept.cpp)
