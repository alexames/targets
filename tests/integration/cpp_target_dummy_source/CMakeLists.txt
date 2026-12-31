# Configure-mode regression test for the placeholder translation unit of the C++ rules.
#
# Every library these rules create is a compiled one, so a consumer sees the same usage
# requirements however it reached the target. A library with nothing of its own to compile
# therefore gets the shipped dummy.cpp: that covers a header-only library (public files, no
# private translation unit) and a codegen library whose translation units are produced by
# custom commands (no files at all). Both are asserted here, because each reaches the
# placeholder by a different route through the file lists.
#
# The placeholder is a copy of the shipped cmake/dummy.cpp; a checkout or package that
# failed to ship it fails loudly rather than producing a library with no translation unit. The copy
# lies in the build tree, so that the path of its object is short.
#
# A FATAL_ERROR in any assertion makes configuration exit non-zero and fails the CTest.

cmake_minimum_required(VERSION 3.20)
project(TestCppTargetDummySource LANGUAGES CXX)

list(APPEND CMAKE_MODULE_PATH "${CMAKE_CURRENT_LIST_DIR}/../../../cmake")
include(Targets)

# (1) Header-only library: only public headers -> STATIC carrying the placeholder TU.
cpp_library(
  TARGET HeaderOnlyLib
  SOURCES PUBLIC header_only.h
)

get_target_property(_ho_type HeaderOnlyLib TYPE)
if(NOT _ho_type STREQUAL "STATIC_LIBRARY")
  message(FATAL_ERROR
    "header-only cpp_library must be STATIC_LIBRARY, got '${_ho_type}'")
endif()

get_target_property(_ho_sources HeaderOnlyLib SOURCES)
if(NOT "${CMAKE_BINARY_DIR}/_targets/dummy.cpp" IN_LIST _ho_sources)
  message(FATAL_ERROR
    "header-only library must carry the dummy.cpp placeholder TU, got: '${_ho_sources}'")
endif()

# (2) Source-less, header-less library -> STATIC carrying the dummy.cpp placeholder TU. The
# public definition is what the library offers consumers; a library offering nothing at all is
# rejected, and a usage requirement keeps this one file-less, which is the shape under test.
cpp_library(
  TARGET GeneratedLib
  DEFINITIONS
    PUBLIC
      GENERATED_LIB_AVAILABLE=1
)

get_target_property(_gen_type GeneratedLib TYPE)
if(NOT _gen_type STREQUAL "STATIC_LIBRARY")
  message(FATAL_ERROR
    "source-less cpp_library must be STATIC_LIBRARY, got '${_gen_type}'")
endif()

get_target_property(_gen_sources GeneratedLib SOURCES)
if(NOT "${CMAKE_BINARY_DIR}/_targets/dummy.cpp" IN_LIST _gen_sources)
  message(FATAL_ERROR
    "source-less STATIC library must carry the dummy.cpp placeholder TU, got: "
    "'${_gen_sources}'")
endif()

message(STATUS "cpp_target dummy.cpp placeholder test passed")
