cmake_minimum_required(VERSION 3.20)
project(CacheProbe LANGUAGES NONE)
include("${repo}/cmake/Targets.cmake")
add_executable(host IMPORTED)
set_target_properties(host PROPERTIES IMPORTED_LOCATION "${CMAKE_COMMAND}")
targets_codegen(TARGET generate CACHEABLE TOOL host
  INPUTS schema.txt DEPENDENCIES generator.cmake nested.txt
  OUTPUTS generated.txt BYPRODUCTS extra.txt
  WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}"
  ARGUMENTS "-Dout=${CMAKE_CURRENT_BINARY_DIR}" "-Doption=${option}" -P generator.cmake)
