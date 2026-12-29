cpp_binary(TARGET Later SOURCES ../empty_main.cpp)
genrule(TARGET LaterRule TOOL cmake OUTPUTS later.txt ARGUMENTS -E touch <OUTPUT>)
