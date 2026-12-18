# End-to-end consumer for the in-repo vcpkg overlay port.
#
# Regression test for https://github.com/alexames/targets/issues/2: the in-repo
# ports/targets portfile installed a layout whose TargetsConfig.cmake pointed at CMake
# modules that did not exist, so find_package(Targets CONFIG REQUIRED) failed. CI
# configures this project with the vcpkg toolchain and --overlay-ports=<repo>/ports, so
# it consumes the package exactly as the port installs it. Configuration only succeeds if
# the port installs a working layout: find_package must locate the package and the
# included CMake modules must define the cpp_* rules used below.

cmake_minimum_required(VERSION 3.20)
project(ConsumeTargetsPort LANGUAGES CXX)

# Pin the advertised version to lock in the version-consistency fix (issue #11): the port
# installs a TargetsConfigVersion.cmake generated from project(VERSION 0.9.0), so requiring
# 0.9.0 must succeed. This regresses if the version sources drift back out of sync.
find_package(Targets 0.9.0 CONFIG REQUIRED)

cpp_library(
  TARGET Greeter
  SOURCES src/greeter.cpp
  HEADERS greeter.h
  HEADER_DIR ${CMAKE_CURRENT_SOURCE_DIR}/include
  INCLUDES
    PUBLIC include
)

# A library with public headers and no translation unit of its own reaches the same shipped
# dummy.cpp through the installed package layout. greet links it, so `cmake --build` compiles
# and archives it, and the linker opens the archive.
cpp_library(
  TARGET Motto
  HEADERS motto.h
  HEADER_DIR ${CMAKE_CURRENT_SOURCE_DIR}/include
  INCLUDES
    PUBLIC include
)

get_target_property(_motto_type Motto TYPE)
if(NOT _motto_type STREQUAL "STATIC_LIBRARY")
  message(FATAL_ERROR
    "header-only cpp_library must be STATIC_LIBRARY from the installed port, got "
    "'${_motto_type}'")
endif()

cpp_binary(
  TARGET greet
  SOURCES src/main.cpp
  DEPENDENCIES
    Greeter Motto
)

# Exercise the source-less STATIC fallback from the INSTALLED package layout (issue #7).
# A library with neither SOURCES nor HEADERS must resolve the shipped dummy.cpp placeholder
# TU from share/targets/cmake/dummy.cpp and build as a STATIC library. Previously the
# fallback pointed at the wrong directory and the port shipped no dummy.cpp, so a port
# consumer could never create such a target. This target is part of the default build, so
# `cmake --build` compiles the installed dummy.cpp end-to-end.
cpp_library(
  TARGET GeneratedPlaceholder
  DEFINITIONS
    PUBLIC
      GENERATED_PLACEHOLDER_AVAILABLE=1
)

get_target_property(_placeholder_type GeneratedPlaceholder TYPE)
if(NOT _placeholder_type STREQUAL "STATIC_LIBRARY")
  message(FATAL_ERROR
    "source-less cpp_library must be STATIC_LIBRARY from the installed port, got "
    "'${_placeholder_type}' (issue #7)")
endif()

message(STATUS "consume_port: found Targets via the installed port and defined targets")

targets_tools_dir(tools)
foreach(asset cmake_parser.py cmake_regenerate.py cmake_file_sync.py vcpkg_scanner.py
    ../docs/API.md ../claude/skills/targets-author/SKILL.md ../claude/skills/targets-audit/SKILL.md)
  if(NOT EXISTS "${tools}/${asset}")
    message(FATAL_ERROR "Missing installed asset ${asset}")
  endif()
endforeach()
foreach(pass RANGE 1 2)
  targets_deploy_claude_skills(DESTINATION "${CMAKE_CURRENT_BINARY_DIR}/skills")
endforeach()
if(NOT EXISTS "${CMAKE_CURRENT_BINARY_DIR}/skills/targets-author/SKILL.md")
  message(FATAL_ERROR "Missing deployed skill")
endif()
