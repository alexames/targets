cmake_minimum_required(VERSION 3.20)
project(Guide LANGUAGES CXX)
find_package(Targets CONFIG REQUIRED)
targets_configure(HEADER_DIR . TESTING TEST_FRAMEWORK none
  CODEGEN_CACHE "${CMAKE_CURRENT_BINARY_DIR}/cache")

include(guide.cmake)
include(enum_library.cmake)
enum_library(TARGET Suits ENUMS suits.txt)

cpp_test(
  TARGET GuideTest
  SOURCES guide_test.cpp
  DEPENDENCIES Names Suits
  DATA Report Shaders
)
add_test(NAME Reader COMMAND Reader WORKING_DIRECTORY "$<TARGET_FILE_DIR:Reader>")
