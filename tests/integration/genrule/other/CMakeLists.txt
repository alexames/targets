genrule(TARGET Other TOOL "${CMAKE_COMMAND}" OUTPUTS deep/other.txt ARGUMENTS -E touch <OUTPUT>)
genrule(TARGET Made TOOL cmake INPUTS ../join.cpp OUTPUTS made.cpp ARGUMENTS -E copy <INPUT> <OUTPUT>)

# The files of a rule in another directory, and all of them private.
cpp_binary(TARGET Second SOURCES Generated::Enums second.cpp)
