# CTest gets each case of a Google Test program once. The program only lists cases, so any package
# with these targets will do.
cmake_minimum_required(VERSION 3.20)
project(GtestDiscovery LANGUAGES CXX)
include("${repo}/cmake/Targets.cmake")
targets_configure(TESTING TEST_DISCOVERY ${mode})
add_library(GTest::gtest INTERFACE IMPORTED GLOBAL)
cpp_test(TARGET Many SOURCES many.cpp NO_MAIN)
