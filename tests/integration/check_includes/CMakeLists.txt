cmake_minimum_required(VERSION 3.20)
project(Ordinary LANGUAGES CXX)
include("${repo}/cmake/Targets.cmake")

if(scenario STREQUAL "unknown")
  targets_check_includes(TARGETS Missing)
elseif(scenario STREQUAL "imported")
  add_library(Found INTERFACE IMPORTED)
  targets_check_includes(TARGETS Found)
elseif(scenario STREQUAL "exclude")
  targets_check_includes(EXCLUDE no_such_folder)
elseif(scenario STREQUAL "misspelled")
  targets_check_includes(EXCLUDES third_party)
else()
  # The targets can follow, here and below.
  if(scenario STREQUAL "some")
    targets_check_includes(TARGETS A B Outside)
  else()
    targets_check_includes(EXCLUDE third_party Left)
  endif()
  add_subdirectory(own)
  add_subdirectory(shared)
  add_subdirectory(third_party)

  add_library(Left STATIC left.cpp)
  target_link_libraries(Left PRIVATE Mid)

  # It names the header by its place, which belongs to several libraries.
  add_executable(Outside outside.cpp)

  # A rule has to list what it uses of them.
  cpp_library(TARGET Ruled SOURCES PRIVATE ruled.cpp DEPENDENCIES PRIVATE B)
  cpp_library(TARGET RuledWell SOURCES PRIVATE ruled_well.cpp DEPENDENCIES PRIVATE B A)
endif()
