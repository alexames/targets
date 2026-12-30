# Which rules take PUBLIC and PRIVATE.
#
# Nothing links an executable, so cpp_binary() and cpp_test() take plain lists and reject both
# keywords. A library has to say for every value which of the two it is. Each list reaches the
# target through a command of its own, so each is checked on its own.
#
# -DSCENARIO selects what to declare. A rejected call ends the configure with its diagnostic,
# which the test harness matches. If the call goes through, the scenario ends with ACCEPTED,
# which the harness fails on. An accepted declaration is checked here and ends with a marker of
# its own. No language is enabled, so every scenario ends before CMake would generate.

cmake_minimum_required(VERSION 3.20)
project(TestVisibility LANGUAGES NONE)
if(CMAKE_VERSION VERSION_LESS 3.28 AND SCENARIO STREQUAL "accepted")
  enable_language(CXX) # Or older versions accept no COMPILE_FEATURES.
endif()

list(APPEND CMAKE_MODULE_PATH "${CMAKE_CURRENT_LIST_DIR}/../../../cmake")
include(Targets)
enable_testing()

# Separate private and public roots, so a file resolved against the wrong one names a path that
# is not there. They are in the build tree to keep source_group(TREE) happy.
set(source_dir "${CMAKE_CURRENT_BINARY_DIR}/src")
set(header_dir "${CMAKE_CURRENT_BINARY_DIR}/include")
file(WRITE "${source_dir}/main.cpp" "int main() { return 0; }\n")
file(WRITE "${source_dir}/PRIVATE" "")
file(WRITE "${header_dir}/pub.hpp" "#pragma once\n")
add_library(Dependency INTERFACE)
add_library(PlatformDependency INTERFACE)

# One value for each list, and the property that it has to reach.
set(SOURCES_VALUE main.cpp)
set(INCLUDES_VALUE "${header_dir}")
set(DEFINITIONS_VALUE FLAG=1)
set(COMPILE_FEATURES_VALUE cxx_std_17)
set(COPTS_VALUE -DFROM_COPTS)
set(LINKOPTS_VALUE -L/nowhere)
set(DEPENDENCIES_VALUE Dependency)
set(PRECOMPILE_HEADERS_VALUE <string>)
set(lists SOURCES INCLUDES DEFINITIONS COMPILE_FEATURES COPTS LINKOPTS DEPENDENCIES)
set(properties SOURCES INCLUDE_DIRECTORIES COMPILE_DEFINITIONS COMPILE_FEATURES COMPILE_OPTIONS
  LINK_OPTIONS LINK_LIBRARIES)

# Fail unless a property of target holds value and the interface property does not.
function(expect_private target property value)
  get_target_property(actual ${target} ${property})
  if(NOT "${value}" IN_LIST actual)
    message(FATAL_ERROR "VISIBILITY_ASSERT: ${property} of ${target} lacks '${value}': ${actual}")
  endif()
  if(NOT property STREQUAL "SOURCES")
    get_target_property(actual ${target} INTERFACE_${property})
    if("${value}" IN_LIST actual)
      message(FATAL_ERROR "VISIBILITY_ASSERT: ${target} passes ${property} on: ${actual}")
    endif()
  endif()
endfunction()

if(SCENARIO STREQUAL "accepted")
  string(TOUPPER "${CMAKE_HOST_SYSTEM_NAME}" host)
  string(REPLACE DARWIN MACOS host "${host}")
  foreach(rule cpp_binary cpp_test)
    set(arguments "")
    foreach(list IN LISTS lists)
      list(APPEND arguments ${list} ${${list}_VALUE})
    endforeach()
    # A platform bucket ends a list, and LITERAL passes a keyword on as a value.
    set(options "")
    if(rule STREQUAL "cpp_test")
      set(options FRAMEWORK none)
    endif()
    cmake_language(CALL ${rule} TARGET ${rule}_plain SOURCE_DIR "${source_dir}"
      HEADER_DIR "${header_dir}" ${options} ${arguments} ${host} PlatformDependency)
    cmake_language(CALL ${rule} TARGET ${rule}_literal SOURCE_DIR "${source_dir}" ${options}
      SOURCES main.cpp LITERAL PRIVATE DEFINITIONS LITERAL PUBLIC LITERAL INTERFACE LITERAL LITERAL)

    foreach(list property IN ZIP_LISTS lists properties)
      set(value "${${list}_VALUE}")
      if(list STREQUAL "SOURCES")
        set(value "${source_dir}/main.cpp")
      endif()
      expect_private(${rule}_plain ${property} "${value}")
    endforeach()
    expect_private(${rule}_plain LINK_LIBRARIES PlatformDependency)
    expect_private(${rule}_literal SOURCES "${source_dir}/PRIVATE")
    foreach(value PUBLIC INTERFACE LITERAL)
      expect_private(${rule}_literal COMPILE_DEFINITIONS ${value})
    endforeach()
  endforeach()
  message(FATAL_ERROR "VISIBILITY_OK")

elseif(SCENARIO STREQUAL "headers")
  # The deprecated spelling of a public file list resolves against HEADER_DIR on every rule.
  cpp_binary(TARGET Headers SOURCE_DIR "${source_dir}" HEADER_DIR "${header_dir}"
    SOURCES main.cpp HEADERS pub.hpp)
  expect_private(Headers SOURCES "${source_dir}/main.cpp")
  expect_private(Headers SOURCES "${header_dir}/pub.hpp")
  message(FATAL_ERROR "VISIBILITY_OK")

elseif(SCENARIO STREQUAL "keyword")
  # RULE puts the value of LIST under KEYWORD.
  set(sources SOURCES main.cpp)
  if(LIST STREQUAL "SOURCES")
    set(sources "")
  endif()
  cmake_language(CALL ${RULE} TARGET Declared SOURCE_DIR "${source_dir}" ${sources}
    ${LIST} ${KEYWORD} ${${LIST}_VALUE})
  message(FATAL_ERROR "ACCEPTED")

elseif(SCENARIO STREQUAL "late_keyword")
  cpp_binary(TARGET Declared SOURCE_DIR "${source_dir}" SOURCES main.cpp
    DEPENDENCIES Dependency PRIVATE PlatformDependency)
  message(FATAL_ERROR "ACCEPTED")

elseif(SCENARIO STREQUAL "library")
  # A library with a value of LIST that has no keyword.
  cpp_library(TARGET Declared SOURCE_DIR "${source_dir}" SOURCES PRIVATE main.cpp
    ${LIST} ${${LIST}_VALUE})
  message(FATAL_ERROR "ACCEPTED")

elseif(SCENARIO STREQUAL "interface")
  cpp_library(TARGET Declared HEADER_DIR "${header_dir}" SOURCES PUBLIC pub.hpp
    DEPENDENCIES INTERFACE Dependency)
  message(FATAL_ERROR "ACCEPTED")

else()
  message(FATAL_ERROR "test harness: unknown or unset SCENARIO '${SCENARIO}'")
endif()
