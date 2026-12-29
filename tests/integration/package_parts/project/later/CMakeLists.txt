project(Later VERSION 1.0 LANGUAGES CXX)
targets_configure(${settings})
cpp_library(TARGET Engine ${shared} SOURCES PUBLIC Engine.h PRIVATE Engine.cpp)
cpp_library(TARGET Extension ${shared} SOURCES PUBLIC Extension.h PRIVATE Extension.cpp
  DEPENDENCIES PRIVATE Engine)
cpp_library(TARGET Records STATIC SOURCES PUBLIC Records.h PRIVATE Records.cpp)
# Launcher does not need this one.
cpp_library(TARGET Wheel ${shared} SOURCES PUBLIC Wheel.h PRIVATE Wheel.cpp)
cpp_binary(TARGET Worker SOURCES Worker.cpp DEPENDENCIES Wheel)
cpp_library(TARGET Base INSTALL SOURCES PUBLIC Base.h PRIVATE Base.cpp)
