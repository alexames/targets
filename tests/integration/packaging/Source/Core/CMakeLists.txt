genrule(TARGET Letters TOOL cmake INPUTS count.txt OUTPUTS core/count.h
  ARGUMENTS -E copy <INPUT> <OUTPUT>)
cpp_library(TARGET Core ${install}
  SOURCES PUBLIC core/core.h Letters PRIVATE core.cpp
  DEPENDENCIES PUBLIC letters::letters PRIVATE numbers::numbers)
