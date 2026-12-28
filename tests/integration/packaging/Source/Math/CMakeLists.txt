# The package of this private dependency exists only here. It must not reach consumers.
cpp_library(TARGET Math SHARED EXPORT_HEADER ${install}
  SOURCES PUBLIC math/math.h PRIVATE math.cpp
  DATA sines.txt
  DEPENDENCIES PRIVATE hidden::hidden)
if(mode STREQUAL "full")
  # A shared library that only this one needs. Nothing puts it beside this library in the build.
  target_link_libraries(Math PRIVATE glue::glue)
  target_compile_definitions(Math PRIVATE WITH_GLUE)
endif()
