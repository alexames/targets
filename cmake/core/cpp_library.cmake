# cpp_library(): the library rule of cpp_target.cmake.

include_guard(GLOBAL)

get_filename_component(_TARGETS_CORE_DIR "${CMAKE_CURRENT_LIST_FILE}" PATH)
include("${_TARGETS_CORE_DIR}/cpp_target.cmake")

# Define a C++ library target: STATIC unless SHARED is given, with a namespace alias derived
# from its directory. Takes the arguments that all C++ rules share, under the
# grammar a library uses -- every visibility-taking list requires PUBLIC or PRIVATE on each
# entry. docs/API.md is the reference; _targets_add_cpp_target() carries the contract and the failure
# conditions.
function(cpp_library)
  _targets_parse_cpp_rule(0 LIBRARY "" "" "")
  _targets_add_cpp_target(cpp_library)
endfunction()
