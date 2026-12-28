# Read the arguments of rules without making any targets.
#
#   -Drules=<rule>...      print the arguments that each rule accepts
#   -Dsnippets=<file>...   stop at calls with arguments that a rule does not accept
cmake_minimum_required(VERSION 3.20)
if(POLICY CMP0174)
  cmake_policy(SET CMP0174 NEW)
endif()
macro(define_property)
endmacro()
include("${repo}/cmake/Targets.cmake")
set(PROJECT_NAME Documentation)
set(PROJECT_SOURCE_DIR "${CMAKE_SOURCE_DIR}")
set(PROJECT_BINARY_DIR "${CMAKE_BINARY_DIR}")
set(CMAKE_TESTING_ENABLED ON)

# Each rule parses its arguments first. Take the place of that command, and return from the rule.
macro(cmake_parse_arguments mode first prefix options values lists)
  if(rules)
    message("${_rule}=${options};${values};${lists}")
  else()
    _cmake_parse_arguments(PARSE_ARGV ${first} ${prefix} "${options}" "${values}" "${lists}")
    if(NOT "${${prefix}_UNPARSED_ARGUMENTS}" STREQUAL "")
      message(SEND_ERROR
        "${_snippet}: ${CMAKE_CURRENT_FUNCTION} does not accept ${${prefix}_UNPARSED_ARGUMENTS}")
    endif()
  endif()
  return()
endmacro()

foreach(_rule IN LISTS rules)
  cmake_language(CALL ${_rule})
endforeach()

# The other commands of the snippets do nothing here.
foreach(_command project find_package add_library add_executable add_subdirectory add_custom_command
    add_custom_target add_test install target_compile_definitions target_compile_options
    target_include_directories target_link_libraries target_sources set_target_properties
    gtest_discover_tests import_all targets_import_all)
  cmake_language(EVAL CODE "macro(${_command})\nendmacro()")
endforeach()
macro(include)
endmacro()
foreach(_snippet IN LISTS snippets)
  _include("${_snippet}")
endforeach()
