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
# The program gets its arguments as they are. Before 3.31, CMake loses empty ones and splits others.
if(CMAKE_VERSION VERSION_LESS 3.31)
  cpp_test(TARGET Arguments SOURCES arguments.cpp NO_MAIN LABELS arguments ARGS EXTRA_ARGS DISCOVERY_MODE)
else()
  cpp_test(TARGET Arguments SOURCES arguments.cpp NO_MAIN LABELS arguments DEFINITIONS MORE
    ARGS EXTRA_ARGS "" "a;b" DISCOVERY_MODE)
endif()
# This program lists no case.
cpp_test(TARGET Empty SOURCES empty.cpp NO_MAIN LABELS empty)
# CTest knows a test by its name, so one of these gets what the other one asks for.
foreach(name First Second)
  cpp_test(TARGET ${name} SOURCES one.cpp NO_MAIN DEFINITIONS NAME="Same" LABELS ${name})
endforeach()
