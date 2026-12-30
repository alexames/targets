# The lists of files, options, packages and targets that are not part of cpp_target_options take
# platform keywords as well. Each has an entry for another platform here, which does not exist. A
# list can be empty, because the variable in it can be.
cmake_minimum_required(VERSION 3.20)
project(PlatformLists VERSION 1.0 LANGUAGES CXX)
include("${repo}/cmake/Targets.cmake")
_targets_get_current_platform(here)
set(other ANDROID)
if(here STREQUAL other)
  set(other EMSCRIPTEN)
endif()
set(nothing "")
targets_configure(SANITIZERS ${other} thread ${here} address DEFINITIONS ${nothing}
  DEPENDENCIES ${nothing})

function(expect what expected)
  if(NOT "${ARGN}" STREQUAL "${expected}")
    message(SEND_ERROR "${what}: '${ARGN}', expected '${expected}'")
  endif()
endfunction()

_targets_setting(sanitizers SANITIZERS)
expect("SANITIZERS of the project" address ${sanitizers})

genrule(
  TARGET Made
  TOOL ${other} missing.py DEFAULT tool.cmake
  INPUTS ${other} missing.txt
  FOR_EACH input.txt ${other} missing.txt
  OUTPUTS <STEM>.out ${other} <STEM>.so
  BYPRODUCTS ${other} <STEM>.log
  ENVIRONMENT GREETING=hello ${other} GREETING=nobody
  # Words for the tool are its own.
  ARGUMENTS <OUTPUT> LINUX WINDOWS DEFAULT LITERAL
  ALL
)
get_property(files TARGET Made PROPERTY TARGETS_GENERATED_FILES)
expect("Files of the rule" "${CMAKE_CURRENT_BINARY_DIR}/input.out" ${files})

genrule(TARGET Nowhere TOOL tool.cmake FOR_EACH ${other} missing.txt OUTPUTS <STEM>.cpp)
genrule(TARGET Nothing TOOL tool.cmake FOR_EACH ${nothing} OUTPUTS <STEM>.cpp INPUTS ${nothing}
  ARGUMENTS ${nothing} ENVIRONMENT ${nothing} BYPRODUCTS ${nothing})
foreach(rule Nowhere Nothing)
  get_property(files TARGET ${rule} PROPERTY TARGETS_GENERATED_FILES)
  expect("Files of ${rule}" "" ${files})
endforeach()

embed_binary(TARGET Embedded FILES input.txt ${other} missing.bin)
get_property(files TARGET Embedded PROPERTY TARGETS_GENERATED_FILES)
list(LENGTH files count)
expect("Number of files with the data" 2 ${count})

cpp_binary(
  TARGET App
  SOURCES main.cpp Nowhere Nothing
  PRECOMPILE_HEADERS <vector> ${other} <missing>
  SANITIZERS ${other} thread
)
get_property(headers TARGET App PROPERTY PRECOMPILE_HEADERS)
expect("PRECOMPILE_HEADERS" "<vector>" ${headers})
get_property(options TARGET App PROPERTY COMPILE_OPTIONS)
if("${options}" MATCHES "sanitize")
  message(SEND_ERROR "App has a sanitizer of another platform, or of the project: ${options}")
endif()

targets_resources(TARGET App FILES input.txt ${other} missing.txt DIRECTORIES ${other} missing)
targets_resources(TARGET App FILES ${other} missing.txt DIRECTORIES ${nothing})

enable_testing()
targets_test(NAME Echo COMMAND "${CMAKE_COMMAND}" -E echo LINUX WINDOWS
  LABELS WINDOWS LINUX ENVIRONMENT A=1 ${other} B=2 DEPENDENCIES App ${other} Missing
  RESOURCE_LOCK ${nothing})
get_property(environment TEST Echo PROPERTY ENVIRONMENT)
expect("ENVIRONMENT of the test" "A=1" ${environment})
get_property(labels TEST Echo PROPERTY LABELS)
expect("LABELS of the test" "WINDOWS;LINUX" ${labels})

targets_package(
  NAME PlatformLists
  BINARIES App ${other} Missing
  FILES input.txt main.cpp ${other} missing.txt
  EXCLUDE *.cpp ${other} *.txt
  ARCHIVES ${other} DEB ${here} TGZ
  LIBRARIES ${nothing}
  RUNTIME_SEARCH_DIRS ${nothing}
)
