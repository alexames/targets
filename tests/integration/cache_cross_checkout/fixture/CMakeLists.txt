# The project copied into each of the two checkouts the cross-checkout test builds.
#
# Driven with -DTARGETS_CMAKE_DIR (directory holding Targets.cmake) and -DSHARED_INCLUDE_DIR
# (include root outside both checkouts). Both are required.

cmake_minimum_required(VERSION 3.20)
project(TargetsCacheCrossCheckout LANGUAGES CXX)

if(NOT DEFINED TARGETS_CMAKE_DIR)
  message(FATAL_ERROR "cache_cross_checkout fixture: -DTARGETS_CMAKE_DIR is required")
endif()
if(NOT DEFINED SHARED_INCLUDE_DIR)
  message(FATAL_ERROR "cache_cross_checkout fixture: -DSHARED_INCLUDE_DIR is required")
endif()

list(APPEND CMAKE_MODULE_PATH "${TARGETS_CMAKE_DIR}")
include(Targets)
targets_configure(CXX_STANDARD 20)  # ccache refuses the option for 23 of clang-cl.

# REQUIRED, so a cache binary that stopped being findable between the driver's search and
# this configure fails loudly instead of producing a build that reports success and shares
# nothing.
targets_enable_compiler_cache(REQUIRED)

# SHARED_INCLUDE_DIR names a directory outside both checkouts, standing in for the vcpkg tree
# a real project compiles against. ccache rewrites only the paths under its base directory,
# which holds one checkout: an include root outside both is spelled identically on both command
# lines, while one living inside a checkout is rewritten for that checkout and left absolute
# for the other, which costs the second compile its direct-mode hit.
#
# The generated header puts the build tree on the include path, which the base directory has to
# cover as well.
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/generated/generated.hpp"
  "#pragma once\ninline int generated() { return 1; }\n")
cpp_library(
  TARGET cache_fixture
  SOURCES
    PRIVATE
      cached.cpp
      beside.hpp
      "${CMAKE_CURRENT_BINARY_DIR}/generated/generated.hpp"
  INCLUDES
    PRIVATE
      "${CMAKE_CURRENT_BINARY_DIR}/generated"
      "${SHARED_INCLUDE_DIR}")
cpp_binary(TARGET cache_app SOURCES main.cpp DEPENDENCIES cache_fixture)
