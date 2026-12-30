genrule(TARGET There TOOL ../write.cmake OUTPUTS there.txt ARGUMENTS there <OUTPUT>)
genrule(TARGET Elsewhere TOOL ../write.cmake OUTPUTS $<CONFIG>/$<LOWER_CASE:$<CONFIG>>.cpp
  ARGUMENTS "void in_$<CONFIG>() {}" <OUTPUT>)
