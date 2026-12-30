# Conditions of all kinds. Each entry in one stands for itself, and an empty one for nothing.
set(debug "$<CONFIG:Debug>")
cpp_library(TARGET Plugin SHARED SOURCES PRIVATE plugin.cpp)
# The folder of these sources is not among the include directories.
cpp_library(TARGET Objects OBJECT SOURCE_DIR objects SOURCES PRIVATE objects.cpp
  PRECOMPILE_HEADERS PRIVATE "$<${debug}:objects.h>")
cpp_library(TARGET Near HEADER_DIR near SOURCES PUBLIC near.h)
genrule(TARGET Made TOOL ../write.cmake OUTPUTS "$<${debug}:made/$<CONFIG>/part/made.h>"
  ARGUMENTS "#define MADE \"made \"" "$<${debug}:<OUTPUTS>>")
# The condition has a header and a source. Release looks in their folder, too.
genrule(TARGET Mixed TOOL ../write.cmake OUTPUTS "$<IF:${debug},mixed/trace.h;mixed/trace.cpp,mixed/none.cpp>"
  ARGUMENTS "#define TRACE \"trace \"" <OUTPUTS>)
genrule(TARGET Apart TOOL ../write.cmake OUTPUTS "$<IF:${debug},apart/one/x.txt,apart/x.txt>" ARGUMENTS x <OUTPUT>)
# These have an expression inside of a name, and those that take the files write them out. The first one
# is the same in every configuration.
genrule(TARGET Same TOOL ../write.cmake OUTPUTS "same$<$<NOT:0>:_everywhere>.txt" ARGUMENTS same <OUTPUT>)
genrule(TARGET Level TOOL ../write.cmake OUTPUTS $<CONFIG>/level.txt ARGUMENTS $<CONFIG> <OUTPUT>)
genrule(TARGET lists TOOL ../write.cmake OUTPUTS "$<IF:${debug},low,high>.txt" ARGUMENTS $<CONFIG> <OUTPUT>)
# A slash at the end of a folder leaves out its name only under DIRECTORIES of a package.
genrule(TARGET Help TOOL ../write.cmake OUTPUT_DIRECTORIES "$<1:$<CONFIG>/help>/"
  ARGUMENTS help $<CONFIG>/help/topics.html)
genrule(TARGET Pages TOOL ../write.cmake OUTPUT_DIRECTORIES $<CONFIG>/pages/
  ARGUMENTS page $<CONFIG>/pages/start.html)
genrule(TARGET Sheets TOOL ../write.cmake OUTPUT_DIRECTORIES "$<CONFIG>$<IF:${debug},/low/,/high/>"
  ARGUMENTS sheet "$<CONFIG>/$<IF:${debug},low,high>/sheet.txt")
cpp_binary(TARGET Conditions
  SOURCES main.cpp Made Mixed "$<${debug}:$<TARGET_OBJECTS:Objects>;only.h;$<1:debug.cpp>;>"
    "$<IF:${debug},debug/kind.h;debug/first.h,release/kind.h;release.cpp;more.cpp>"
  INCLUDES "$<IF:${debug},debug,release>/"
  PRECOMPILE_HEADERS "$<${debug}:debug/first.h;<cstdio$<ANGLE-R>>" "$<1:near.h;cstdlib>"
  DEPENDENCIES Near
  DATA "$<${debug}:a.txt;$<TARGET_FILE:Plugin>;;$<$<NOT:0>:b.txt;folder>;>" Apart
    "$<IF:${debug},c.txt;d.txt,e.txt>" "$<$<IN_LIST:$<CONFIG>,Release;MinSizeRel>:f.txt>"
    "$<IF:${debug},other,plain>/config.txt" "${CMAKE_CURRENT_BINARY_DIR}/$<CONFIG>/help/"
    "$<${debug}:${CMAKE_CURRENT_BINARY_DIR}/Debug/level.txt>" "$<JOIN:${CMAKE_CURRENT_SOURCE_DIR};a.txt,/>"
    "$<${debug}:${CMAKE_CURRENT_BINARY_DIR}/../conditions/low.txt>" "lists/$<IF:${debug},low/,high/>" Sheets
  PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${PROJECT_BINARY_DIR}/conditions/bin/$<CONFIG>")
# A rule has the name of this folder. The slash says that the folder is meant.
targets_resources(TARGET Conditions DIRECTORIES "$<${debug}:lists/>")
targets_resources(TARGET Conditions DESTINATION more DIRECTORIES "$<IF:${debug},lists/low,lists/high>/")

# Rules make these files. The sources have a similar one, in a folder with the name of the first rule.
set_property(TARGET Plugin PROPERTY LISTED "${CMAKE_CURRENT_SOURCE_DIR}/a.txt" /nowhere/b.txt)
genrule(TARGET other TOOL ../write.cmake OUTPUTS $<CONFIG>/config.txt ARGUMENTS config- <OUTPUT>)
genrule(TARGET Lower TOOL ../write.cmake OUTPUTS $<LOWER_CASE:$<CONFIG>>.txt ARGUMENTS $<CONFIG>- <OUTPUT>)
genrule(TARGET Either TOOL ../write.cmake OUTPUTS "$<IF:${debug},either/d.txt,either/r.txt>"
  ARGUMENTS either- <OUTPUT>)
# The sources have the file for Release, and a rule makes the one for Debug.
genrule(TARGET Part TOOL ../write.cmake OUTPUTS part_debug.txt ARGUMENTS -made <OUTPUT>)
genrule(TARGET Reads TOOL ../join.cmake OUTPUTS $<CONFIG>/reads.txt ARGUMENTS <OUTPUT> <INPUTS>
  INPUTS $<CONFIG>/config.txt $<LOWER_CASE:$<CONFIG>>.txt "$<IF:${debug},either/d.txt,either/r.txt>"
    "$<FILTER:$<TARGET_PROPERTY:Plugin,LISTED>,INCLUDE,a.txt>" "part$<${debug}:_debug>.txt"
    "settings$<${debug}:_debug>.txt" ../$<CONFIG>/name.txt)
targets_package(NAME Conditions BINARIES INTO program Conditions
  FILES Reads "$<${debug}:a.txt;$<TARGET_FILE:Plugin>;>" $<CONFIG>/config.txt
    Apart "part$<${debug}:_debug>.txt" "settings$<${debug}:_debug>.txt" "$<IF:${debug},low.txt,high.txt>"
    same_everywhere.txt
  DIRECTORIES "$<$<CONFIG:Release>:docs/>" "$<IF:${debug},Debug/pages/,Release/pages/>")
