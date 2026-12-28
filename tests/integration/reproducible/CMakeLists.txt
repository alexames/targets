cmake_minimum_required(VERSION 3.20)
project(Reproducible LANGUAGES CXX)
include("${repo}/cmake/Targets.cmake")
targets_configure(REPRODUCIBLE COMPILER_CACHE ${cache} HEADER_DIR .)

# The files name themselves, some from the source tree and one from the build tree.
file(CONFIGURE OUTPUT "${PROJECT_BINARY_DIR}/generated/generated.h" CONTENT
  "#pragma once\ninline const char* generated() { return __FILE__; }\n")
cpp_library(TARGET Library
  SOURCES
    PUBLIC library.h
    PRIVATE library.cpp "${PROJECT_BINARY_DIR}/generated/generated.h"
  INCLUDES PRIVATE "${PROJECT_BINARY_DIR}/generated")
add_subdirectory(shared)
cpp_binary(TARGET Program SOURCES main.cpp DEPENDENCIES Library Shared)
file(GENERATE OUTPUT "${PROJECT_BINARY_DIR}/files-$<CONFIG>.txt" CONTENT
  "$<TARGET_FILE:Program>;$<TARGET_FILE:Shared>;$<TARGET_FILE:Library>;$<JOIN:$<TARGET_OBJECTS:Library>,$<SEMICOLON>>")
file(WRITE "${PROJECT_BINARY_DIR}/made_with.txt" "${CMAKE_GENERATOR} ${CMAKE_CXX_COMPILER_ID}")
