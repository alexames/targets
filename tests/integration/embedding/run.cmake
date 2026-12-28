# Use Targets from a checkout with add_subdirectory() and FetchContent, from several directories
# that load it by themselves, and from an installation.
cmake_minimum_required(VERSION 3.20)
file(REMOVE_RECURSE "${work}")

function(run)
  execute_process(COMMAND ${ARGV} RESULT_VARIABLE result OUTPUT_VARIABLE output ERROR_VARIABLE output)
  if(NOT result EQUAL 0)
    list(JOIN ARGV " " command)
    message(FATAL_ERROR "${command}\n${output}")
  endif()
endfunction()

run("${CMAKE_COMMAND}" -S "${repo}" -B "${work}/targets" -DTARGETS_BUILD_EXAMPLES=OFF
  -DTARGETS_BUILD_TESTS=OFF)
run("${CMAKE_COMMAND}" --install "${work}/targets" --config Release --prefix "${work}/prefix")
include("${repo}/cmake/TargetsVersion.cmake")
string(REGEX MATCH "^([0-9]+)[.]([0-9]+)" version "${TARGETS_VERSION}")
set(refused 99.0)
if(CMAKE_MATCH_1 EQUAL 0)
  # Before 1.0, each minor version stands for itself.
  math(EXPR before "${CMAKE_MATCH_2}-1")
  math(EXPR after "${CMAKE_MATCH_2}+1")
  set(refused "0.${before}\\;0.${after}\\;1.0")
endif()

foreach(mode subdirectory fetch siblings installed)
  run("${CMAKE_COMMAND}" -S "${CMAKE_CURRENT_LIST_DIR}" -B "${work}/${mode}" -Dmode=${mode}
    "-Drepo=${repo}" "-DCMAKE_PREFIX_PATH=${work}/prefix" -Dversion=${version} "-Drefused=${refused}")
endforeach()

# The project installs its own files, and none of Targets.
run("${CMAKE_COMMAND}" --install "${work}/subdirectory" --config Release --prefix "${work}/out")
file(GLOB_RECURSE files RELATIVE "${work}/out" "${work}/out/*")
if(NOT files STREQUAL "mine.txt")
  message(FATAL_ERROR "Expected only mine.txt, but installed ${files}")
endif()
