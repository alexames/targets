cmake_minimum_required(VERSION 3.20)
project(SharedLibraries LANGUAGES CXX)
include("${repo}/cmake/Targets.cmake")
targets_configure(REPRODUCIBLE CODEGEN_CACHE "${CMAKE_BINARY_DIR}/cache")

cpp_library(TARGET Answer SHARED WINDOWS_EXPORT_ALL_SYMBOLS
  SOURCES PUBLIC answer.h PRIVATE answer.cpp HEADER_DIR . SOURCE_DIR .)
cpp_binary(TARGET Program SOURCES main.cpp DEPENDENCIES Answer)

# The first tool gets a copy of the library beside it. The second one is not of this library, and
# the project puts all that it needs into one folder.
cpp_binary(TARGET Tool SOURCES main.cpp DEPENDENCIES Answer)
genrule(TARGET Cached ALL CACHEABLE TOOL Tool OUTPUTS cached.txt ARGUMENTS <OUTPUT>)
add_executable(PlainTool main.cpp)
target_link_libraries(PlainTool PRIVATE Answer)
set_target_properties(PlainTool Answer PROPERTIES
  RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/tools/$<CONFIG>")
genrule(TARGET Plain ALL TOOL PlainTool OUTPUTS plain.txt ARGUMENTS <OUTPUT>)

file(GENERATE OUTPUT "${CMAKE_BINARY_DIR}/program-$<CONFIG>" CONTENT "$<TARGET_FILE:Program>")
