project(Unchecked LANGUAGES CXX)
targets_configure(INCLUDE_CHECKS OFF)
# Both folders are on the include path, although the rule declares no header in them.
cpp_library(TARGET Unchecked HEADER_DIR include SOURCES PRIVATE unchecked.cpp
  INCLUDES PUBLIC include PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
cpp_library(TARGET UncheckedUser SOURCES PRIVATE user.cpp DEPENDENCIES PRIVATE Unchecked)
