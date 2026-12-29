# Conditions of all kinds. Each entry in one stands for itself, and an empty one for nothing.
set(debug "$<CONFIG:Debug>")
cpp_library(TARGET Plugin SHARED SOURCES PRIVATE plugin.cpp)
# The folder of these sources is not among the include directories.
cpp_library(TARGET Objects OBJECT SOURCE_DIR objects SOURCES PRIVATE objects.cpp
  PRECOMPILE_HEADERS PRIVATE "$<${debug}:objects.h>")
genrule(TARGET Made TOOL ../write.cmake OUTPUTS "$<${debug}:made/$<CONFIG>/part/made.h>"
  ARGUMENTS "#define MADE \"made \"" "$<${debug}:<OUTPUTS>>")
cpp_binary(TARGET Conditions
  SOURCES main.cpp Made "$<${debug}:$<TARGET_OBJECTS:Objects>;$<1:debug.cpp>;>"
    "$<IF:${debug},debug/kind.h;debug/first.h,release/kind.h;release.cpp;more.cpp>"
  INCLUDES "$<IF:${debug},debug,release>"
  PRECOMPILE_HEADERS "$<${debug}:debug/first.h;<cstdio$<ANGLE-R>>"
  DATA "$<${debug}:a.txt;$<TARGET_FILE:Plugin>;;$<$<NOT:0>:b.txt;folder>;>"
    "$<IF:${debug},c.txt;d.txt,e.txt>" "$<$<IN_LIST:$<CONFIG>,Release;MinSizeRel>:f.txt>"
  PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${PROJECT_BINARY_DIR}/conditions/bin/$<CONFIG>")

# Rules make these files. The folder other of the sources has a similar one.
set_property(TARGET Plugin PROPERTY LISTED "${CMAKE_CURRENT_SOURCE_DIR}/a.txt" /nowhere/b.txt)
genrule(TARGET Config TOOL ../write.cmake OUTPUTS $<CONFIG>/config.txt ARGUMENTS config- <OUTPUT>)
genrule(TARGET Lower TOOL ../write.cmake OUTPUTS $<LOWER_CASE:$<CONFIG>>.txt ARGUMENTS $<CONFIG>- <OUTPUT>)
genrule(TARGET Either TOOL ../write.cmake OUTPUTS "$<IF:${debug},either/d.txt,either/r.txt>"
  ARGUMENTS either- <OUTPUT>)
genrule(TARGET Reads TOOL ../join.cmake OUTPUTS $<CONFIG>/reads.txt ARGUMENTS <OUTPUT> <INPUTS>
  INPUTS $<CONFIG>/config.txt $<LOWER_CASE:$<CONFIG>>.txt "$<IF:${debug},either/d.txt,either/r.txt>"
    "$<FILTER:$<TARGET_PROPERTY:Plugin,LISTED>,INCLUDE,a.txt>")
targets_package(NAME Conditions FILES Reads "$<${debug}:a.txt;$<TARGET_FILE:Plugin>;>" $<CONFIG>/config.txt
  DIRECTORIES "$<$<CONFIG:Release>:docs/>")
