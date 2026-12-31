# Example: a rule of your own that creates another kind of target.
cmake_minimum_required(VERSION 3.20)
project(CustomRule LANGUAGES NONE)
include("${CMAKE_CURRENT_LIST_DIR}/../../cmake/Targets.cmake")

# A linkable bundle of scripts carries a path and optional usage requirements.
function(script_bundle)
  cmake_parse_arguments(PARSE_ARGV 0 bundle "" "TARGET" "FILES;DEFINITIONS")
  if(bundle_UNPARSED_ARGUMENTS OR NOT bundle_TARGET OR NOT bundle_FILES)
    message(FATAL_ERROR "script_bundle requires TARGET and FILES")
  endif()
  targets_filter_platforms(files ${bundle_FILES})
  targets_split_visibility(LIBRARY DEFINITIONS ${bundle_DEFINITIONS})
  if(PRIVATE_DEFINITIONS)
    message(FATAL_ERROR "script_bundle only exports PUBLIC definitions")
  endif()
  add_library("${bundle_TARGET}" INTERFACE)
  target_compile_definitions("${bundle_TARGET}" INTERFACE ${PUBLIC_DEFINITIONS})
  set_property(TARGET "${bundle_TARGET}" PROPERTY SCRIPT_FILES "${files}")
  targets_identity("${bundle_TARGET}")
  targets_register("${bundle_TARGET}" SCRIPT)
endfunction()

script_bundle(
  TARGET Scripts
  FILES
    hello.lua
  DEFINITIONS
    PUBLIC
      HAVE_SCRIPTS
)
get_target_property(folder CustomRule::Scripts FOLDER)
get_target_property(defs Scripts INTERFACE_COMPILE_DEFINITIONS)
if(NOT folder STREQUAL "CustomRule" OR NOT defs STREQUAL "HAVE_SCRIPTS")
  message(FATAL_ERROR "script_bundle metadata mismatch")
endif()
