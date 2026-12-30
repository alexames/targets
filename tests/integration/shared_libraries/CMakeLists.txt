cmake_minimum_required(VERSION 3.20)
project(SharedLibraries LANGUAGES CXX)
include("${repo}/cmake/Targets.cmake")
targets_configure(REPRODUCIBLE CODEGEN_CACHE "${CMAKE_BINARY_DIR}/cache")

cpp_library(TARGET Answer SHARED WINDOWS_EXPORT_ALL_SYMBOLS
  SOURCES PUBLIC answer.h PRIVATE answer.cpp HEADER_DIR . SOURCE_DIR .)
cpp_binary(TARGET Program SOURCES main.cpp DEPENDENCIES Answer)

# This one knows only a library that uses the first.
cpp_library(TARGET Middle SHARED WINDOWS_EXPORT_ALL_SYMBOLS
  SOURCES PUBLIC middle.h PRIVATE middle.cpp HEADER_DIR . SOURCE_DIR . DEPENDENCIES PRIVATE Answer)
cpp_binary(TARGET Indirect SOURCES indirect.cpp DEPENDENCIES Middle)

# The build itself makes this imported library, and names only the file that a linker reads.
set(external "${CMAKE_BINARY_DIR}/external")
set(shared "${external}/${CMAKE_SHARED_LIBRARY_PREFIX}Answer${CMAKE_SHARED_LIBRARY_SUFFIX}")
set(linked "${shared}")
if(CMAKE_IMPORT_LIBRARY_SUFFIX)
  set(linked "${external}/${CMAKE_IMPORT_LIBRARY_PREFIX}Answer${CMAKE_IMPORT_LIBRARY_SUFFIX}")
endif()
add_custom_command(OUTPUT "${external}/stamp" BYPRODUCTS "${linked}"
  COMMAND "${CMAKE_COMMAND}" -E make_directory "${external}"
  COMMAND "${CMAKE_COMMAND}" -E copy "$<TARGET_FILE:Answer>" "$<TARGET_LINKER_FILE:Answer>" "${external}"
  COMMAND "${CMAKE_COMMAND}" -E touch "${external}/stamp"
  DEPENDS Answer)
add_custom_target(MakeExternal DEPENDS "${external}/stamp")
add_library(External SHARED IMPORTED)
set_target_properties(External PROPERTIES IMPORTED_LOCATION "${shared}" IMPORTED_IMPLIB "${linked}")
add_dependencies(External MakeExternal)
cpp_binary(TARGET UsesExternal SOURCES external.cpp DEPENDENCIES External
  PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/uses/$<CONFIG>")

# The first tool gets a copy of the library beside it. The second one is not of this library, and
# the project puts all that it needs into one folder.
cpp_binary(TARGET Tool SOURCES main.cpp DEPENDENCIES Answer)
genrule(TARGET Cached ALL CACHEABLE TOOL Tool OUTPUTS cached.txt ARGUMENTS <OUTPUT>)
add_executable(PlainTool main.cpp)
target_link_libraries(PlainTool PRIVATE Answer)
set_target_properties(PlainTool Answer PROPERTIES
  RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/tools/$<CONFIG>")
genrule(TARGET Plain ALL TOOL PlainTool OUTPUTS plain.txt ARGUMENTS <OUTPUT>)

file(GENERATE OUTPUT "${CMAKE_BINARY_DIR}/programs-$<CONFIG>"
  CONTENT "$<TARGET_FILE:Program>;$<TARGET_FILE:Indirect>")
