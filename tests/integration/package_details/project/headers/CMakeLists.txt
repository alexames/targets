# Headers whose place in the package is not plain
project(Headers VERSION 1.2 LANGUAGES CXX)

# A library of plain CMake, whose header is listed as a file
add_library(Plain STATIC "${CMAKE_SOURCE_DIR}/Plain.cpp")
target_include_directories(Plain PUBLIC "${CMAKE_SOURCE_DIR}/include")
targets_package(NAME Headers LIBRARIES Plain FILES INTO include "${CMAKE_SOURCE_DIR}/include/Plain.h")

# Nothing in this package is made for a processor.
cpp_library(TARGET Portable INTERFACE HEADER_DIR "${CMAKE_SOURCE_DIR}/include" SOURCES PUBLIC Portable.h)
targets_package(NAME Portable LIBRARIES Portable)

# Paths with a condition, and with the name of the configuration
genrule(TARGET Value TOOL make_value.cmake OUTPUTS made/$<CONFIG>/value.h
  ARGUMENTS "-Dto=<OUTPUT>" -Dvalue=$<IF:$<CONFIG:Debug>,1,2>)
set(debug "${CMAKE_CURRENT_SOURCE_DIR}/debug")
set(other "${CMAKE_CURRENT_SOURCE_DIR}/other")
cpp_library(TARGET Varying ${places} INSTALL
  SOURCES PUBLIC Varying.h Value "$<IF:$<CONFIG:Debug>,${debug}/config.h,${other}/config.h>"
    PRIVATE Varying.cpp
  INCLUDES PUBLIC "${CMAKE_CURRENT_BINARY_DIR}/made/$<CONFIG>" "$<IF:$<CONFIG:Debug>,${debug},${other}>")
