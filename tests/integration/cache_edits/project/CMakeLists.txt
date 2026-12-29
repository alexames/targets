# Each program exits with the number that run.cmake writes into a file behind it.
cmake_minimum_required(VERSION 3.20)
project(Edits LANGUAGES CXX)
include("${repo}/cmake/Targets.cmake")
set(reproducible REPRODUCIBLE)
if(MSVC AND CMAKE_CXX_COMPILER_ID STREQUAL "Clang")
  set(reproducible "")  # No other checkout has the options that clang-cl gets for this.
endif()
targets_configure(CXX_STANDARD 20 ${reproducible})
targets_enable_compiler_cache(PROGRAM "${program}" REQUIRED)

# The program reads the number from a file of its own checkout.
file(CONFIGURE OUTPUT place.h CONTENT "#define PLACE \"@CMAKE_CURRENT_SOURCE_DIR@\"\n" @ONLY)
cpp_binary(TARGET Reading SOURCES reading.cpp "${CMAKE_CURRENT_BINARY_DIR}/place.h"
  INCLUDES "${CMAKE_CURRENT_BINARY_DIR}")
cpp_binary(TARGET Indented SOURCES indented.cpp indented.h)
cpp_binary(TARGET Plain SOURCES plain.cpp common.h)
cpp_binary(TARGET Precompiled SOURCES precompiled.cpp PRECOMPILE_HEADERS common.h)
file(GLOB header RELATIVE "${CMAKE_CURRENT_SOURCE_DIR}" CONFIGURE_DEPENDS renamed/*.h)
cpp_binary(TARGET Renamed SOURCES renamed.cpp ${header})

set(programs Reading Indented Plain Precompiled Renamed)
if(CMAKE_VERSION VERSION_GREATER_EQUAL 3.28 AND CMAKE_CXX_SCANDEP_SOURCE)
  cpp_library(TARGET Numbers SOURCES PRIVATE numbers.cpp)
  target_sources(Numbers PUBLIC FILE_SET CXX_MODULES FILES numbers.cppm)
  # A library hands on the modules of what it links publicly.
  cpp_library(TARGET Math SOURCES PRIVATE math.cpp DEPENDENCIES PUBLIC Numbers)
  cpp_binary(TARGET Imported SOURCES imported.cpp DEPENDENCIES Math)
  set_target_properties(Numbers Imported PROPERTIES CXX_SCAN_FOR_MODULES ON)
  list(APPEND programs Imported)
endif()
file(WRITE "${CMAKE_BINARY_DIR}/programs.txt" "${programs}")
