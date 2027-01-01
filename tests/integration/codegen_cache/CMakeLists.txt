cmake_minimum_required(VERSION 3.20)
project(CacheProbe LANGUAGES NONE)
include("${repo}/cmake/Targets.cmake")
if(DEFINED folder)
  targets_configure(CODEGEN_CACHE "${folder}")
endif()
add_executable(host IMPORTED)
set_target_properties(host PROPERTIES IMPORTED_LOCATION "${CMAKE_COMMAND}")
if(typo)
  genrule(TARGET invalid TOOL host OUTPUTS generated.txt CACCHEABLE)
  message(FATAL_ERROR "accepted misspelled flag")
endif()
genrule(TARGET generate CACHEABLE TOOL host
  ENVIRONMENT DECLARED=yes
  INPUTS schema.txt generator.cmake nested.txt
  OUTPUTS generated.txt BYPRODUCTS extra.txt
  WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}"
  ARGUMENTS "-Dout=${CMAKE_CURRENT_BINARY_DIR}" "-Doption=${option}" -P generator.cmake)
