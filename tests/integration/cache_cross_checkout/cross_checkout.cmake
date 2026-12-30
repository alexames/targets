# Build-mode test for targets_enable_compiler_cache(): a compile in one checkout must be
# served from the cache entry an identical compile in a different checkout stored, and a
# compile that differs must not be.
#
# The configure-mode tests beside this one assert on launcher properties and flags. This one
# compiles, because a launcher that is set and a cache that hits are different claims: every
# ccache counter reads zero under a generator that accepts the launcher and drops it, which
# is indistinguishable from a working cache.
#
# Run with `cmake -P`. Every argument is required:
#   TARGETS_CMAKE_DIR   Directory holding Targets.cmake; the fixture's module path.
#   FIXTURE_DIR         Project copied into each of the two checkouts.
#   SHARED_INCLUDE_SRC  Headers copied to a directory outside both checkouts.
#   WORK_DIR            Scratch tree; erased and rebuilt on every run.
#   TEST_GENERATOR      Generator for the inner builds. Must run a compiler launcher, so
#                       Ninja or a Makefile generator.
#   TEST_MAKE_PROGRAM   Absolute path to the build tool for TEST_GENERATOR.
#   LAYOUT              Where each build tree is: "inside" the source tree or "beside" it.
#   CONFIG              Build configuration.
#   REPRODUCIBLE        Whether to build with that setting of targets_configure().

cmake_minimum_required(VERSION 3.20)

foreach(argument
    TARGETS_CMAKE_DIR
    FIXTURE_DIR
    SHARED_INCLUDE_SRC
    WORK_DIR
    TEST_GENERATOR
    TEST_MAKE_PROGRAM
    LAYOUT
    CONFIG
    REPRODUCIBLE)
  if(NOT DEFINED ${argument})
    message(FATAL_ERROR "cross_checkout: -D${argument} is required")
  endif()
endforeach()

include("${CMAKE_CURRENT_LIST_DIR}/../cache_environment.cmake")
prepare_cache_test(ccache)

# Pinned against a system-wide ccache.conf, which clearing the environment does not reach.
# Statistics off would strand the comparison at zero; direct mode off would leave the
# direct-miss assertion below comparing 0 against 0 and still reporting a pass; the launcher
# itself turns on the depend mode where it needs it.
set(ENV{CCACHE_STATS} "1")
set(ENV{CCACHE_DIRECT} "1")
set(ENV{CCACHE_NODEPEND} "1")

# Pull one counter's value out of PRINTED, the output of `ccache --print-stats`, which prints
# one `name<TAB>value` line per counter. NAME is the counter; its value lands in OUT_VAR in
# the caller's scope. A counter that is not present is a FATAL_ERROR, not a zero.
function(read_counter PRINTED NAME OUT_VAR)
  if(NOT PRINTED MATCHES "(^|\n)${NAME}[ \t]+([0-9]+)")
    message(FATAL_ERROR "cross_checkout: no '${NAME}' counter in:\n${PRINTED}")
  endif()
  set(${OUT_VAR} "${CMAKE_MATCH_2}" PARENT_SCOPE)
endfunction()

# Hits are summed across both of ccache's lookup modes, because either one means the compiler
# did not run. direct_cache_miss is read separately: it counts the direct-mode lookups that
# missed and fell back to the preprocessor, so a fresh one in the second checkout means the
# two compiles' direct-mode keys differ even where the preprocessed fallback still landed a
# hit.
function(read_stats HITS_VAR MISSES_VAR DIRECT_MISSES_VAR)
  execute_process(
    COMMAND "${cache_program}" --print-stats
    OUTPUT_VARIABLE printed
    RESULT_VARIABLE query_result
    OUTPUT_STRIP_TRAILING_WHITESPACE)
  if(NOT query_result EQUAL 0)
    message(FATAL_ERROR
      "cross_checkout: '${cache_program} --print-stats' failed (${query_result})")
  endif()

  read_counter("${printed}" direct_cache_hit direct_hits)
  read_counter("${printed}" preprocessed_cache_hit preprocessed_hits)
  read_counter("${printed}" cache_miss misses)
  read_counter("${printed}" direct_cache_miss direct_misses)
  math(EXPR total_hits "${direct_hits} + ${preprocessed_hits}")

  set(${HITS_VAR} "${total_hits}" PARENT_SCOPE)
  set(${MISSES_VAR} "${misses}" PARENT_SCOPE)
  set(${DIRECT_MISSES_VAR} "${direct_misses}" PARENT_SCOPE)
endfunction()

execute_process(
  COMMAND "${cache_program}" --print-stats
  OUTPUT_VARIABLE preflight
  RESULT_VARIABLE preflight_result
  OUTPUT_STRIP_TRAILING_WHITESPACE)
if(NOT preflight_result EQUAL 0)
  skip_test("${cache_program} cannot --print-stats, so no hit can be counted")
endif()
foreach(counter direct_cache_hit preprocessed_cache_hit cache_miss direct_cache_miss)
  if(NOT preflight MATCHES "(^|\n)${counter}[ \t]")
    skip_test("${cache_program} --print-stats reports no '${counter}' counter")
  endif()
endforeach()

# Run one command, and report what it printed.
function(run_step LABEL OUTPUT_VAR)
  execute_process(COMMAND ${ARGN}
    RESULT_VARIABLE result OUTPUT_VARIABLE printed ERROR_VARIABLE printed)
  message(STATUS "${LABEL}:\n${printed}")
  if(NOT result EQUAL 0)
    message(FATAL_ERROR "cross_checkout: ${LABEL} failed (${result})")
  endif()
  set(${OUTPUT_VAR} "${printed}" PARENT_SCOPE)
endfunction()

# ccache writes the paths under its base directory relative to the compile's working
# directory. Two checkouts therefore spell their paths alike when each has its build tree in
# the same place relative to its sources, whether that is inside them or beside them.
function(locate NAME SOURCE_VAR BUILD_VAR)
  if(LAYOUT STREQUAL "inside")
    set(${SOURCE_VAR} "${WORK_DIR}/${NAME}" PARENT_SCOPE)
    set(${BUILD_VAR} "${WORK_DIR}/${NAME}/build" PARENT_SCOPE)
  else()
    set(${SOURCE_VAR} "${WORK_DIR}/${NAME}/source" PARENT_SCOPE)
    set(${BUILD_VAR} "${WORK_DIR}/${NAME}/build" PARENT_SCOPE)
  endif()
endfunction()

# Build one checkout and run its program, which has to exit with EXPECTED.
function(build_checkout NAME EXPECTED)
  locate(${NAME} source build)
  run_step("build ${NAME}" printed "${CMAKE_COMMAND}" --build "${build}")
  # cl warns for each file when it has to choose between two debug formats.
  if(printed MATCHES "D9025")
    message(FATAL_ERROR "cross_checkout: the compiler warns about its debug format")
  endif()
  file(GLOB program "${build}/cache_app" "${build}/cache_app.exe")
  execute_process(COMMAND "${program}" RESULT_VARIABLE result)
  if(NOT result EQUAL EXPECTED)
    message(FATAL_ERROR
      "cross_checkout: the program of ${NAME} exits with ${result}, but its sources say "
      "${EXPECTED}. It was linked from an object that another checkout compiled.")
  endif()
  if(WIN32 AND EXISTS "${build}/cache_app.ilk" AND NOT EXISTS "${build}/cache_app.pdb")
    message(FATAL_ERROR "cross_checkout: the program of ${NAME} has no .pdb")
  endif()
endfunction()

# The trailing slash on each source copies its contents; without one the directory itself
# would be nested inside the destination.
file(COPY "${SHARED_INCLUDE_SRC}/" DESTINATION "${WORK_DIR}/shared_include")
foreach(checkout treeA treeB)
  locate(${checkout} source build)
  file(COPY "${FIXTURE_DIR}/" DESTINATION "${source}")
  run_step("configure ${checkout}" printed
    "${CMAKE_COMMAND}"
    -G "${TEST_GENERATOR}"
    "-DCMAKE_MAKE_PROGRAM=${TEST_MAKE_PROGRAM}"
    "-DCMAKE_BUILD_TYPE=${CONFIG}"
    "-DTARGETS_REPRODUCIBLE=${REPRODUCIBLE}"
    "-DTARGETS_CMAKE_DIR=${TARGETS_CMAKE_DIR}"
    "-DSHARED_INCLUDE_DIR=${WORK_DIR}/shared_include"
    -S "${source}"
    -B "${build}")
  if(REPRODUCIBLE AND printed MATCHES "MSVC-like command-line")
    skip_test("clang-cl gets its path maps in options that no other checkout has")
  endif()
endforeach()

execute_process(
  COMMAND "${cache_program}" --zero-stats
  RESULT_VARIABLE zero_result
  OUTPUT_QUIET)
if(NOT zero_result EQUAL 0)
  message(FATAL_ERROR "cross_checkout: '${cache_program} --zero-stats' failed (${zero_result})")
endif()

build_checkout(treeA 1)
read_stats(first_hits first_misses first_direct_misses)
if(NOT first_hits EQUAL 0 OR first_misses EQUAL 0)
  message(FATAL_ERROR
    "cross_checkout: the first checkout recorded ${first_hits} hit(s) and ${first_misses} "
    "miss(es) against an empty cache, expected no hits and at least one miss. A hit in the "
    "second checkout proves nothing unless the first one is what stored the entry.")
endif()

build_checkout(treeB 1)
read_stats(second_hits second_misses second_direct_misses)

if(NOT second_hits GREATER first_hits)
  message(FATAL_ERROR
    "cross_checkout: the second checkout produced no cache hit (still ${second_hits}), so "
    "nothing it compiled was served from the entry the first checkout stored")
endif()
if(NOT second_misses EQUAL first_misses)
  message(FATAL_ERROR
    "cross_checkout: the second checkout recorded ${second_misses} miss(es) against the "
    "first checkout's ${first_misses}, so at least one compile hashed differently across "
    "the two")
endif()
if(NOT second_direct_misses EQUAL first_direct_misses)
  message(FATAL_ERROR
    "cross_checkout: the second checkout recorded ${second_direct_misses} direct miss(es) "
    "against the first checkout's ${first_direct_misses}. Its compile reached the cache by "
    "preprocessing first, so the two command lines differ somewhere ccache did not "
    "rewrite.")
endif()

# A header that differs between the checkouts must not match the first one's object. ccache
# 4.12.2 to 4.13 can get this wrong for a header that cl finds beside its includer.
locate(treeB source build)
file(WRITE "${source}/beside.hpp" "#pragma once\ninline int beside() { return 2; }\n")
build_checkout(treeB 2)

message(STATUS
  "cross_checkout: hits ${first_hits} -> ${second_hits}, misses ${first_misses} -> "
  "${second_misses}, direct misses ${first_direct_misses} -> ${second_direct_misses}")
