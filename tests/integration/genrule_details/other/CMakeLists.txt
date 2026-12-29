cpp_binary(TARGET Tool SOURCES tool.cpp)
genrule(TARGET Script TOOL cmake INPUTS ../write.py OUTPUTS made.py ARGUMENTS -E copy <INPUT> <OUTPUT>)
genrule(TARGET Description TOOL cmake INPUTS in.txt OUTPUTS description.txt ARGUMENTS -E copy <INPUT> <OUTPUT>)
