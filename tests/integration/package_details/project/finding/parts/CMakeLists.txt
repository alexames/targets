# Two of these packages have the names of components of format, which nothing asks targets_configure()
# for. The name of another one begins like that of a package that the config lists.
project(Ends VERSION 1.0 LANGUAGES CXX)
targets_configure(DEPENDENCIES "core CONFIG" "wide CONFIG" "wide_more CONFIG" "tool CONFIG")
find_package(format CONFIG REQUIRED COMPONENTS wide)
set(tool "")
if(CMAKE_VERSION VERSION_GREATER_EQUAL 3.21)  # It tells which package has brought this target.
  set(tool format::tool)
endif()
cpp_library(TARGET Ends ${places} SOURCES PUBLIC Ends.h PRIVATE Ends.cpp
  DEPENDENCIES PUBLIC format::core format::wide wide_more::wide_more ${tool})
targets_package(NAME Ends LIBRARIES Ends DEPENDENCIES "wide CONFIG")
