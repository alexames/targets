cmake_minimum_required(VERSION 3.20)
project(Reproducible LANGUAGES CXX)
include("${repo}/cmake/Targets.cmake")
targets_configure(REPRODUCIBLE COMPILER_CACHE ${cache} HEADER_DIR .)

# The files name themselves. They come from the source tree, also with a name that begins like that
# of the build folder, from the build tree, also from its top folder, and from outside of both.
file(CONFIGURE OUTPUT "${PROJECT_BINARY_DIR}/generated/generated.h" CONTENT
  "#pragma once\ninline const char* generated() { return __FILE__; }\n")
genrule(TARGET Made TOOL make.cmake OUTPUTS made.h ARGUMENTS <OUTPUT>)
cpp_library(TARGET Library
  SOURCES
    PUBLIC library.h
    PRIVATE library.cpp build_info.h Made "${PROJECT_BINARY_DIR}/generated/generated.h"
  INCLUDES PRIVATE "${PROJECT_BINARY_DIR}/generated" "${external}")
add_subdirectory(shared)
cpp_binary(TARGET Program SOURCES main.cpp DEPENDENCIES Library Shared)
file(GENERATE OUTPUT "${PROJECT_BINARY_DIR}/files-$<CONFIG>.txt" CONTENT
  "$<TARGET_FILE:Program>;$<TARGET_FILE:Shared>;$<TARGET_FILE:Library>;$<JOIN:$<TARGET_OBJECTS:Library>,$<SEMICOLON>>")
file(WRITE "${PROJECT_BINARY_DIR}/made_with.txt" "${CMAKE_GENERATOR} ${CMAKE_CXX_COMPILER_ID}")
