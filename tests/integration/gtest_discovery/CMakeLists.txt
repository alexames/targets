# CTest gets each case of a Google Test program once. The program only lists cases, so any package
# with these targets will do.
cmake_minimum_required(VERSION 3.20)
project(GtestDiscovery LANGUAGES CXX)
include("${repo}/cmake/Targets.cmake")
targets_configure(TESTING TEST_DISCOVERY ${mode})
add_library(GTest::gtest INTERFACE IMPORTED GLOBAL)
cpp_test(TARGET Many SOURCES many.cpp NO_MAIN)
# Each configuration has tests of its own.
cpp_test(TARGET Conditional SOURCES one.cpp NO_MAIN DEFINITIONS NAME="In$<CONFIG>" LABELS conditional)
# CTest knows a test by its name, so one of these gets what the other one asks for.
foreach(name First Second)
  cpp_test(TARGET ${name} SOURCES one.cpp NO_MAIN DEFINITIONS NAME="Same" LABELS ${name})
endforeach()
