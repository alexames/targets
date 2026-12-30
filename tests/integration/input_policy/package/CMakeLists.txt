# A package that only this directory finds.
add_library(package::package INTERFACE IMPORTED)
set_target_properties(package::package PROPERTIES
  INTERFACE_INCLUDE_DIRECTORIES "${CMAKE_CURRENT_SOURCE_DIR}/include")
cpp_library(TARGET Package SOURCES PRIVATE package.cpp DEPENDENCIES PRIVATE package::package)

add_custom_command(OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/made/made.h"
  COMMAND "${CMAKE_COMMAND}" -E sleep 1
  COMMAND "${CMAKE_COMMAND}" -E make_directory "${CMAKE_CURRENT_BINARY_DIR}/made"
  COMMAND "${CMAKE_COMMAND}" -E touch "${CMAKE_CURRENT_BINARY_DIR}/made/made.h")
add_custom_target(make_header DEPENDS "${CMAKE_CURRENT_BINARY_DIR}/made/made.h")
