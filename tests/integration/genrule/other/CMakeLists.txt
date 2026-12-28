genrule(TARGET Other TOOL "${CMAKE_COMMAND}" OUTPUTS deep/other.txt ARGUMENTS -E touch <OUTPUT>)

# The files of a rule in another directory, and all of them private.
cpp_binary(TARGET Second SOURCES Generated::Enums second.cpp)
