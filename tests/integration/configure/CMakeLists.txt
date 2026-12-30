# targets_configure(). -Dscenario selects a case.
cmake_minimum_required(VERSION 3.20)
set(targets "${CMAKE_CURRENT_LIST_DIR}/../../../cmake/Targets.cmake")
if(scenario STREQUAL "before_project")
  include("${targets}")
  targets_configure(CXX_STANDARD 20)
  message(FATAL_ERROR "ACCEPTED")
endif()

set(languages NONE)
if(scenario MATCHES "^(on|off|order|cache|sanitizers)$")
  set(languages CXX)
endif()
project(Configure LANGUAGES ${languages})

# Stop if a call changes the variables of the project around it, or adds one that does not say
# where it comes from. ARGN is a pattern for further ones.
set(names arguments cfg choice default entry help key kind language launcher list name program
  reproducible top type value variable variables version)
foreach(_name IN LISTS names)
  set("${_name}" "mine")
endforeach()
function(remember_variables)
  get_directory_property(known VARIABLES)
  set(known "${known}" PARENT_SCOPE)
endfunction()
function(expect_same_variables call)
  get_directory_property(now VARIABLES)
  list(REMOVE_ITEM now ${known} known call)
  list(FILTER now EXCLUDE REGEX "^(_?TARGETS_|_targets_|CMAKE_|ARG[CNV]|BUILD_TESTING$|${ARGN})")
  foreach(_name IN LISTS names)
    if(NOT "${${_name}}" STREQUAL "mine")
      list(APPEND now ${_name})
    endif()
  endforeach()
  if(now)
    message(SEND_ERROR "${call} changes these variables of the project: ${now}")
  endif()
endfunction()

if(scenario STREQUAL "on")
  add_subdirectory(embedded/first)
  get_property(folders GLOBAL PROPERTY USE_FOLDERS)
  if("${folders}" STREQUAL "ON")
    message(SEND_ERROR "An embedded project turned USE_FOLDERS on")
  endif()
endif()
if(scenario STREQUAL "cache")
  # Version 0.15 left its defaults here. Somebody has changed the second one.
  set(TARGETS_STAGE_RUNTIME_DLLS ON CACHE BOOL "Copy dependency runtime DLLs next to each executable")
  set(TARGETS_SCAN_FOR_MODULES ON CACHE BOOL "Leave module-import scanning to CMake's default")
endif()
remember_variables()
include("${targets}")
expect_same_variables("include(Targets)" "Python")

function(expect target property expected)
  get_property(actual TARGET ${target} PROPERTY ${property})
  if(NOT "${actual}" STREQUAL "${expected}")
    message(SEND_ERROR "${target}: ${property} is '${actual}', not '${expected}'")
  endif()
endfunction()

function(expect_option target pattern count)
  get_property(options TARGET ${target} PROPERTY COMPILE_OPTIONS)
  list(FILTER options INCLUDE REGEX "${pattern}")
  list(LENGTH options found)
  if(NOT found EQUAL count)
    message(SEND_ERROR "${target}: ${found} options match '${pattern}', not ${count}: ${options}")
  endif()
endfunction()

set(sources "${CMAKE_CURRENT_BINARY_DIR}/sources")
file(CONFIGURE OUTPUT "${sources}/part.cpp" CONTENT
  "#ifdef _WIN32\n__declspec(dllexport)\n#endif\nint part() { return 1; }\n")
file(CONFIGURE OUTPUT "${sources}/main.cpp" CONTENT
  "#ifdef _WIN32\n__declspec(dllimport)\n#endif\nint part();\nint main() { return part() - 1; }\n")

if(scenario STREQUAL "on")
  # A package may give its caller variables, and may change some.
  file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/packages/FirstConfig.cmake"
    "add_library(First::first INTERFACE IMPORTED)\nset(First_NOTE \"a\\\\b;c\")\n"
    "list(APPEND CMAKE_MODULE_PATH first/modules)\n")
  file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/packages/FirstConfigVersion.cmake"
    "set(PACKAGE_VERSION 1.3)\nset(PACKAGE_VERSION_COMPATIBLE TRUE)\n")
  set(CMAKE_PREFIX_PATH "${CMAKE_CURRENT_BINARY_DIR}/packages")
  set(elsewhere LINUX)
  if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
    set(elsewhere WINDOWS)
  endif()

  # The rules win over these.
  set(CMAKE_COMPILE_WARNING_AS_ERROR ON)
  set(CMAKE_INTERPROCEDURAL_OPTIMIZATION_RELEASE ON)

  remember_variables()
  targets_configure(
    SOURCE_ROOT src
    BINARY_ROOT out
    HEADER_DIR include
    CXX_STANDARD 20
    WARNINGS strict
    WERROR
    LTO
    POSITION_INDEPENDENT_CODE
    DEFINITIONS EVERYWHERE=1 ${elsewhere} ELSEWHERE=1
    COPTS ${elsewhere} --no-such-option
    LINKOPTS ${elsewhere} --no-such-option
    SCAN_FOR_MODULES y
    EDIT_AND_CONTINUE 2
    STAGE_RUNTIME_DLLS ON
    REPRODUCIBLE
    INCLUDE_CHECKS on
    IDE_FOLDERS
    COMPILE_COMMANDS
    TESTING
    TEST_FRAMEWORK none
    TEST_DISCOVERY PRE_TEST
    COMPILER_CACHE OFF
    DEPENDENCIES "First 1.2 CONFIG" ${elsewhere} Missing)
  expect_same_variables(targets_configure "First")

  if(NOT TARGET First::first OR NOT First_FOUND OR NOT First_VERSION STREQUAL "1.3"
     OR NOT First_NOTE STREQUAL "a\\b;c" OR NOT "first/modules" IN_LIST CMAKE_MODULE_PATH)
    message(SEND_ERROR "The package is incomplete here: ${First_VERSION} ${First_NOTE}")
  endif()

  cpp_library(TARGET Header SOURCES PUBLIC header.h DEPENDENCIES PUBLIC First::first)
  cpp_library(TARGET Part SHARED SOURCES PRIVATE "${sources}/part.cpp"
    PRECOMPILE_HEADERS <vector> PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${PROJECT_BINARY_DIR}/part")
  cpp_test(TARGET RunPart SOURCES "${sources}/main.cpp" DEPENDENCIES Part Header)
  cpp_library(TARGET Bare STATIC SOURCES PRIVATE "${sources}/part.cpp" NO_DEFAULT_FLAGS)
  cpp_library(TARGET Alone SOURCES PRIVATE "${sources}/part.cpp" NO_WERROR NO_LTO NO_PIC
    WARNINGS off CXX_STANDARD 23)

  expect(Header CXX_STANDARD 20)
  get_property(includes TARGET Header PROPERTY INTERFACE_INCLUDE_DIRECTORIES)
  if(NOT includes MATCHES "${CMAKE_CURRENT_LIST_DIR}/include[>;]")
    message(SEND_ERROR "Header: the include path is '${includes}'")
  endif()
  foreach(target Part RunPart)
    expect(${target} CXX_STANDARD 20)
    expect(${target} POSITION_INDEPENDENT_CODE ON)
    expect(${target} COMPILE_DEFINITIONS "EVERYWHERE=1")
    expect_option(${target} "/WX" 1)
    expect_option(${target} "-Werror" 1)
    expect_option(${target} "/W4" 1)
    expect_option(${target} "deterministic|date-time" 1)
    expect_option(${target} "no-such-option" 0)
  endforeach()
  expect(Bare COMPILE_DEFINITIONS "")
  expect(Bare CXX_STANDARD 20)
  expect(Bare POSITION_INDEPENDENT_CODE "")
  expect_option(Bare "/WX|/W4" 0)
  expect(Alone CXX_STANDARD 23)
  expect(Alone POSITION_INDEPENDENT_CODE OFF)
  expect(Alone INTERPROCEDURAL_OPTIMIZATION OFF)
  expect(Alone INTERPROCEDURAL_OPTIMIZATION_RELEASE OFF)
  expect(Alone COMPILE_WARNING_AS_ERROR OFF)
  expect(Alone COMPILE_DEFINITIONS "EVERYWHERE=1")
  expect_option(Alone "/WX" 0)
  expect_option(Alone "/W0" 1)
  if(CMAKE_VERSION VERSION_GREATER_EQUAL 3.28)
    set(scans "")
    if(CMAKE_CXX_SCANDEP_SOURCE AND CMAKE_GENERATOR MATCHES "Ninja|Visual Studio")
      set(scans ON)
    endif()
    expect(Part CXX_SCAN_FOR_MODULES "${scans}")
  endif()
  get_property(folders GLOBAL PROPERTY USE_FOLDERS)
  if(NOT folders OR NOT CMAKE_EXPORT_COMPILE_COMMANDS OR NOT BUILD_TESTING
     OR NOT CMAKE_TESTING_ENABLED
     OR NOT CMAKE_GTEST_DISCOVER_TESTS_DISCOVERY_MODE STREQUAL "PRE_TEST")
    message(SEND_ERROR "A setting for the directory is missing")
  endif()
  add_subdirectory(embedded)
  get_property(folders GLOBAL PROPERTY USE_FOLDERS)
  if(NOT folders OR NOT CMAKE_GTEST_DISCOVER_TESTS_DISCOVERY_MODE STREQUAL "PRE_TEST")
    message(SEND_ERROR "An embedded project changed USE_FOLDERS or TEST_DISCOVERY")
  endif()

elseif(scenario STREQUAL "off")
  # Another project of the build has tests.
  set(BUILD_TESTING ON CACHE BOOL "" FORCE)
  # The variables are the defaults of a project that does not say otherwise.
  foreach(key WERROR LTO POSITION_INDEPENDENT_CODE SCAN_FOR_MODULES EDIT_AND_CONTINUE
      STAGE_RUNTIME_DLLS REPRODUCIBLE INCLUDE_CHECKS)
    set(TARGETS_DEFAULT_${key} ON)
  endforeach()
  targets_configure(WERROR OFF LTO off POSITION_INDEPENDENT_CODE NO SCAN_FOR_MODULES FALSE
    EDIT_AND_CONTINUE 0 STAGE_RUNTIME_DLLS "" REPRODUCIBLE n INCLUDE_CHECKS Tool-NOTFOUND
    IDE_FOLDERS OFF COMPILE_COMMANDS OFF TESTING OFF CXX_STANDARD "" HEADER_DIR ""
    WARNINGS "" SANITIZERS "")
  cpp_library(TARGET Part SHARED SOURCES PRIVATE "${sources}/part.cpp"
    PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${PROJECT_BINARY_DIR}/part")
  cpp_binary(TARGET UsePart SOURCES "${sources}/main.cpp" DEPENDENCIES Part)
  cpp_test(TARGET Skipped SOURCES missing.cpp)
  expect(Part CXX_STANDARD 23)
  expect(Part POSITION_INDEPENDENT_CODE OFF)
  expect(Part INTERPROCEDURAL_OPTIMIZATION OFF)
  expect_option(Part "/WX|/ZI|deterministic|date-time" 0)
  if(CMAKE_VERSION VERSION_GREATER_EQUAL 3.28)
    expect(Part CXX_SCAN_FOR_MODULES OFF)
  endif()
  get_property(folders GLOBAL PROPERTY USE_FOLDERS)
  if(folders OR CMAKE_EXPORT_COMPILE_COMMANDS OR BUILD_TESTING OR CMAKE_TESTING_ENABLED
     OR TARGET Skipped OR TARGET _check_inputs_Part)
    message(SEND_ERROR "A setting is still on")
  endif()
  if(NOT "$CACHE{BUILD_TESTING}")
    message(SEND_ERROR "TESTING OFF turned the tests of the whole build off")
  endif()
  add_subdirectory(embedded/tests)

elseif(scenario STREQUAL "order")
  # Each of these outranks the ones before it.
  cpp_library(TARGET Fallback SOURCES PRIVATE "${sources}/part.cpp")
  set(CMAKE_CXX_STANDARD 17)
  set(CMAKE_CXX_EXTENSIONS ON)
  cpp_library(TARGET Native SOURCES PRIVATE "${sources}/part.cpp")
  set(TARGETS_DEFAULT_CXX_STANDARD 20)
  cpp_library(TARGET Default SOURCES PRIVATE "${sources}/part.cpp")
  set(CMAKE_EXPORT_COMPILE_COMMANDS ON)
  targets_configure(CXX_STANDARD 14 COMPILE_COMMANDS OFF)
  if(NOT CMAKE_EXPORT_COMPILE_COMMANDS)
    message(SEND_ERROR "COMPILE_COMMANDS wins over CMAKE_EXPORT_COMPILE_COMMANDS")
  endif()
  set(TARGETS_CXX_STANDARD 11)  # A variable of the project itself has no meaning here.
  cpp_library(TARGET Configured SOURCES PRIVATE "${sources}/part.cpp")
  unset(TARGETS_CXX_STANDARD)
  set(TARGETS_CXX_STANDARD 11 CACHE STRING "" FORCE)
  cpp_library(TARGET CommandLine SOURCES PRIVATE "${sources}/part.cpp")
  cpp_library(TARGET Rule SOURCES PRIVATE "${sources}/part.cpp" CXX_STANDARD 23)
  foreach(pair Fallback=23 Native=17 Default=20 Configured=14 CommandLine=11 Rule=23)
    string(REPLACE "=" ";" pair "${pair}")
    list(GET pair 0 target)
    list(GET pair 1 standard)
    expect(${target} CXX_STANDARD ${standard})
  endforeach()
  expect(Fallback CXX_EXTENSIONS OFF)
  expect(Native CXX_EXTENSIONS ON)
  expect(Native CXX_STANDARD_REQUIRED ON)
  # A project that is embedded here inherits the native variable, as it does without Targets.
  unset(TARGETS_CXX_STANDARD CACHE)
  unset(TARGETS_DEFAULT_CXX_STANDARD)
  add_subdirectory(embedded)
  expect(Embedded CXX_STANDARD 17)

elseif(scenario STREQUAL "cache")
  if(DEFINED CACHE{TARGETS_STAGE_RUNTIME_DLLS} OR NOT DEFINED CACHE{TARGETS_SCAN_FOR_MODULES})
    message(SEND_ERROR "Only the defaults of the former version have to go")
  endif()
  # A second call can turn on what the first one has turned off.
  targets_configure(TESTING OFF)
  targets_configure(TESTING TEST_FRAMEWORK gtest EDIT_AND_CONTINUE CXX_STANDARD 20 WARNINGS strict)
  if(NOT BUILD_TESTING OR NOT CMAKE_TESTING_ENABLED)
    message(SEND_ERROR "TESTING is still off")
  endif()
  # Two settings had another name up to 0.15, which still counts. An empty entry does not.
  set(TARGETS_TEST_FRAMEWORK none CACHE STRING "" FORCE)
  set(TARGETS_EDIT_AND_CONTINUE OFF CACHE STRING "" FORCE)
  foreach(key CXX_STANDARD WARNINGS INCLUDE_CHECKS)
    set(TARGETS_${key} "" CACHE STRING "" FORCE)
  endforeach()
  cpp_test(TARGET New SOURCES "${sources}/part.cpp")
  expect(New LINK_LIBRARIES "")
  expect(New CXX_STANDARD 20)
  expect_option(New "/W4" 1)
  expect_option(New "/ZI" 0)
  if(NOT TARGET _check_inputs_New)
    message(SEND_ERROR "An empty entry of the cache turned the include checks off")
  endif()
  unset(TARGETS_TEST_FRAMEWORK CACHE)
  set(TARGETS_TESTING_FRAMEWORK none CACHE STRING "" FORCE)
  cpp_test(TARGET Old SOURCES "${sources}/part.cpp")
  expect(Old LINK_LIBRARIES "")
  # A variable of that name is for projects that do not choose with targets_configure().
  unset(TARGETS_TESTING_FRAMEWORK CACHE)
  set(TARGETS_TESTING_FRAMEWORK none)
  _targets_setting(configured TEST_FRAMEWORK)
  unset("_targets_${PROJECT_BINARY_DIR}_TEST_FRAMEWORK")
  _targets_setting(former TEST_FRAMEWORK)
  if(NOT "${configured} ${former}" STREQUAL "gtest none")
    message(SEND_ERROR "TEST_FRAMEWORK is ${configured} with the call and ${former} without it")
  endif()

elseif(scenario STREQUAL "sanitizers")
  # A program that links a library with a sanitizer needs its runtime.
  enable_testing()
  foreach(kind STATIC SHARED)
    cpp_library(TARGET Checked${kind} ${kind} SOURCES PRIVATE "${sources}/part.cpp"
      SANITIZERS address)
    cpp_binary(TARGET Use${kind} SOURCES "${sources}/main.cpp" DEPENDENCIES Checked${kind})
    add_test(NAME Use${kind} COMMAND Use${kind})
  endforeach()

elseif(scenario STREQUAL "bad_cached_switch")
  set(TARGETS_WERROR maybe CACHE STRING "")
  cpp_library(TARGET Part SOURCES PRIVATE "${sources}/part.cpp")
  message(FATAL_ERROR "ACCEPTED")

elseif(scenario STREQUAL "bad_cached_program")
  # The path of the program is PROGRAM of targets_enable_compiler_cache().
  set(TARGETS_COMPILER_CACHE "${CMAKE_CURRENT_BINARY_DIR}/bin/ccache" CACHE STRING
    "No help, variable specified on the command line.")
  targets_configure(CXX_STANDARD 20)
  message(FATAL_ERROR "ACCEPTED")

elseif(scenario STREQUAL "bad_cache_mode")
  set(TARGETS_COMPILER_CACHE ccache CACHE STRING "")
  targets_configure(CXX_STANDARD 20)
  message(FATAL_ERROR "ACCEPTED")

elseif(scenario STREQUAL "in_function")
  function(set_up)
    targets_configure(CXX_STANDARD 20)
  endfunction()
  set_up()

else()
  if(scenario STREQUAL "bad_switch")
    targets_configure(WERROR sometimes)
  elseif(scenario STREQUAL "bad_choice")
    targets_configure(TEST_DISCOVERY sometimes)
  elseif(scenario STREQUAL "unknown")
    targets_configure(WERROR ON CXX_STANDRD 20)
  elseif(scenario STREQUAL "missing_value")
    targets_configure(CXX_STANDARD WERROR)
  elseif(scenario STREQUAL "late_dependency")
    cpp_library(TARGET Early DEPENDENCIES PUBLIC Configure::Late)
  elseif(scenario STREQUAL "late_target_of_parent")
    targets_configure(SOURCE_ROOT .)
    add_subdirectory(embedded/late)
  elseif(scenario STREQUAL "unknown_dependency")
    targets_configure(SOURCE_ROOT .)
    cpp_library(TARGET Early DEPENDENCIES PUBLIC Configure::embedded::known::Missing)
  endif()
  message(FATAL_ERROR "ACCEPTED")
endif()
