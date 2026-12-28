# One call of each rule, for a build tree whose cache has the names of all local variables.
cmake_minimum_required(VERSION 3.20)
project(CacheNames VERSION 1.2.3 LANGUAGES CXX)
include("${repo}/cmake/Targets.cmake")
targets_configure(SOURCE_ROOT . TESTING HEADER_DIR include CXX_STANDARD 17 DEFINITIONS FROM_PROJECT=1)

file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/tool.cmake"
  "file(WRITE \"\${CMAKE_ARGV4}\" \"int made() { return 0; }\")\n")
genrule(TARGET Make TOOL "${CMAKE_CURRENT_BINARY_DIR}/tool.cmake" OUTPUTS made.cpp ARGUMENTS <OUTPUT>)
embed_binary(TARGET Embedded FILES CMakeLists.txt)
cpp_binary(TARGET Program SOURCES main.cpp Make
  DEPENDENCIES CacheNames::Library::Library Embedded DATA CMakeLists.txt)
cpp_test(TARGET ProgramTest FRAMEWORK none SOURCES main.cpp Make DEPENDENCIES CacheNames::Library::Library)
targets_resources(TARGET Program FILES main.cpp)
targets_test(NAME Echo COMMAND "${CMAKE_COMMAND}" -E true)
targets_package(NAME CacheNames LIBRARIES CacheNames::Library::Library BINARIES Program
  FILES CMakeLists.txt LICENSE main.cpp)
targets_package_files(PACKAGE CacheNames FILES run.cmake)
targets_validate()
