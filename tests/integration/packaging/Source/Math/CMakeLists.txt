# The package of this private dependency exists only here. It must not reach consumers.
cpp_library(TARGET Math SHARED EXPORT_HEADER ${install}
  SOURCES PUBLIC math/math.h PRIVATE math.cpp
  DATA sines.txt
  DEPENDENCIES PRIVATE hidden::hidden)
