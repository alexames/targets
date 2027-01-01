# Only _targets_add_cpp_target() creates targets that compile something, so that the settings of a project
# reach all of them. A rule that makes a library from generated files goes through
# _targets_generated_library().
cmake_minimum_required(VERSION 3.20)
file(GLOB_RECURSE files "${CMAKE_CURRENT_LIST_DIR}/../../cmake/*.cmake")
set(creators "")
foreach(file IN LISTS files)
  file(STRINGS "${file}" lines REGEX "^[ \t]*(add_library|add_executable)[ \t]*[(]")
  list(FILTER lines EXCLUDE REGEX "[ \t](ALIAS|IMPORTED|INTERFACE)([ \t)]|$)")
  if(lines)
    list(APPEND creators "${file}")
  endif()
endforeach()
if(NOT creators MATCHES "^[^;]*/core/cpp_target[.]cmake$")
  message(FATAL_ERROR "These files create targets, not only cpp_target.cmake: ${creators}")
endif()
