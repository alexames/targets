# Another project, which stays out of the installation. The program that uses it brings it along.
project(Lever LANGUAGES CXX)
targets_configure(SOURCE_ROOT .)
cpp_library(TARGET Lever SHARED INSTALL WINDOWS_EXPORT_ALL_SYMBOLS
  HEADER_DIR .. SOURCES PUBLIC lever/lever.h PRIVATE lever.cpp)
