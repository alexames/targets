# Packages that do not hold everything when a project describes them. Each directory is a project of
# its own. run.cmake writes the sources: X.cpp and X.h for a library X with a function of that name,
# and X.cpp for a program. The minimum version makes CMake choose the behavior of old versions.
cmake_minimum_required(VERSION 3.10)
project(Whole VERSION 1.0 LANGUAGES CXX)
include("${repo}/cmake/Targets.cmake")
set(settings SOURCE_ROOT . HEADER_DIR . REPRODUCIBLE)
targets_configure(${settings})
set(shared SHARED WINDOWS_EXPORT_ALL_SYMBOLS)
foreach(part apps headers bare later cpack)
  add_subdirectory(${part})
endforeach()
