cmake_minimum_required(VERSION 3.15)  # Before 3.20, a directory cannot see what another one generates.
project(Configurations LANGUAGES CXX)
include("${repo}/cmake/Targets.cmake")
set(CMAKE_RUNTIME_OUTPUT_DIRECTORY "$<1:${bin}>")
file(CONFIGURE OUTPUT "${PROJECT_BINARY_DIR}/tree.txt" CONTENT "${tree}")
genrule(TARGET Maps TOOL write.cmake OUTPUT_DIRECTORIES maps ARGUMENTS $<CONFIG> <OUTPUT_DIRECTORY>/name.txt)
cpp_binary(TARGET App SOURCES main.cpp DATA $<CONFIG>/level.txt "${PROJECT_BINARY_DIR}/tree.txt" Maps)

# Each configuration has files of its own: one that is embedded, a header, and a source for one of them.
genrule(TARGET Name TOOL write.cmake OUTPUTS $<CONFIG>/name.txt ARGUMENTS $<CONFIG> <OUTPUT>)
embed_binary(TARGET Embedded FILES Name)
genrule(TARGET Header TOOL write.cmake OUTPUTS made/$<CONFIG>/header/name.h
  ARGUMENTS "#define NAME \"$<CONFIG>\"" <OUTPUT>)
genrule(TARGET Debugging TOOL write.cmake OUTPUTS "$<$<CONFIG:Debug>:debugging.cpp>"
  ARGUMENTS "const char* only() { return \"debugging\"; }" <OUTPUT>)
genrule(TARGET Table TOOL write.cmake OUTPUTS "$<$<CONFIG:Release>:${PROJECT_BINARY_DIR}/table.cpp>"
  ARGUMENTS "const char* only() { return \"table\"; }" <OUTPUT>)
genrule(TARGET Notes TOOL write.cmake OUTPUT_DIRECTORIES "$<$<CONFIG:Debug>:more/notes>"
  ARGUMENTS "a note" more/notes/note.txt)
add_subdirectory(other)
cpp_binary(TARGET Own SOURCES own.cpp Header Debugging Table Elsewhere DATA Notes DEPENDENCIES Embedded
  PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${PROJECT_BINARY_DIR}/own/$<CONFIG>")

# Several files can be in one condition. A name in it means the same file as it does without one.
genrule(TARGET Several TOOL write.cmake OUTPUTS "$<$<CONFIG:Debug>:several/a.txt;several/b.txt>"
  ARGUMENTS several <OUTPUTS>)
genrule(TARGET Joined TOOL join.cmake OUTPUTS joined/$<CONFIG>.txt ARGUMENTS <OUTPUT> <INPUTS>
  INPUTS $<$<CONFIG:Debug>:several/a.txt;Release/level.txt> $<CONFIG>/level.txt
    $<$<CONFIG:Debug>:${PROJECT_BINARY_DIR}/other/there.txt>)
# Only the package needs this one.
genrule(TARGET Alone TOOL write.cmake OUTPUTS $<$<CONFIG:Debug>:alone.txt> ARGUMENTS alone <OUTPUT>)
targets_package(NAME Configurations BINARIES Own
  FILES Notes Joined $<$<CONFIG:Debug>:several/a.txt;several/b.txt> $<$<CONFIG:Debug>:alone.txt>)
add_subdirectory(conditions)
# The run builds this one alone first. Its conditions are not those of the rule that makes the files.
set(made "${PROJECT_BINARY_DIR}/conditions/either")
genrule(TARGET Takes TOOL join.cmake OUTPUTS takes/$<CONFIG>.txt ARGUMENTS <OUTPUT> <INPUTS>
  INPUTS "$<$<CONFIG:Debug>:${made}/d.txt>" "$<$<CONFIG:Release>:${made}/r.txt>")
