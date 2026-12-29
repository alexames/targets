# The first of these packages finds the other ones. A directory that is not around this one has found
# core before.
project(Nested VERSION 1.0 LANGUAGES CXX)
targets_configure(DEPENDENCIES "suite CONFIG" "pieces CONFIG" "core CONFIG")
cpp_library(TARGET Nested ${places} SOURCES PUBLIC Nested.h PRIVATE Nested.cpp
  DEPENDENCIES PUBLIC core::core pieces::small pieces::large)
targets_package(NAME Nested LIBRARIES Nested)

# Only the package suite has the module that finds this one.
set(mine "")
if(CMAKE_VERSION VERSION_GREATER_EQUAL 3.21)
  set(mine Mine::mine)
endif()
cpp_library(TARGET Modular ${places} SOURCES PUBLIC Modular.h PRIVATE Modular.cpp DEPENDENCIES PUBLIC ${mine})
targets_package(NAME Modular LIBRARIES Modular)
# These users have one, too.
cpp_library(TARGET ListedModule ${places} SOURCES PUBLIC ListedModule.h PRIVATE ListedModule.cpp
  DEPENDENCIES PUBLIC ${mine})
targets_package(NAME ListedModule LIBRARIES ListedModule DEPENDENCIES Mine)
