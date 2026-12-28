# Entries of SOURCES that are conditional, made by another target, or not for the compiler, and
# precompiled headers in all their forms.
cmake_minimum_required(VERSION 3.20)
project(Sources LANGUAGES CXX)
include("${repo}/cmake/Targets.cmake")
targets_configure(HEADER_DIR include)
set(root "${CMAKE_CURRENT_BINARY_DIR}/tree")

function(put name)
  string(JOIN "\n" text ${ARGN})
  set(text "${text}\n")
  if(NOT EXISTS "${root}/${name}")
    file(WRITE "${root}/${name}" "${text}")
  endif()
endfunction()

set(dirs SOURCE_DIR "${root}" HEADER_DIR "${root}")

# A path in a condition stays as it is.
put(debug.cpp "int configuration() { return 1\; }")
cpp_library(TARGET FullPath ${dirs} SOURCES PRIVATE $<$<CONFIG:Debug>:${root}/debug.cpp>)

# These have nothing to compile, in one configuration or in all.
put(json.hpp "#pragma once" "inline int json() { return 0; }")
put(json.natvis "<AutoVisualizer xmlns=\"http://schemas.microsoft.com/vstudio/debugger/natvis/2010\"/>")
put(notes.md "Notes")
cpp_library(TARGET Json ${dirs} SOURCES PUBLIC json.hpp PRIVATE json.natvis notes.md)

put(release.cpp "int configuration() { return 2\; }")
put(release_too.cpp "int release_too() { return 0\; }")
cpp_library(TARGET OnlyDebug ${dirs} SOURCES PUBLIC json.hpp
  PRIVATE $<$<CONFIG:Debug>:debug.cpp>)
get_property(header_only TARGET Json PROPERTY TARGETS_HEADER_ONLY)
get_property(maybe TARGET OnlyDebug PROPERTY TARGETS_HEADER_ONLY)
if(NOT header_only OR maybe)
  message(FATAL_ERROR "TARGETS_HEADER_ONLY: Json is ${header_only} and OnlyDebug is ${maybe}")
endif()

put(object.cpp "int object() { return 0\; }")
add_library(Objects OBJECT "${root}/object.cpp")
put(main.cpp
  "int configuration()\;" "int object()\;"
  "int main() { return configuration() + object() - EXPECTED\; }")
cpp_binary(TARGET App SOURCE_DIR "${root}"
  SOURCES main.cpp $<TARGET_OBJECTS:Objects> $<$<CONFIG:Debug>:debug.cpp>
    "$<$<NOT:$<CONFIG:Debug>>:release.cpp;release_too.cpp>"
  DEFINITIONS EXPECTED=$<IF:$<CONFIG:Debug>,1,2>)
cpp_binary(TARGET FullPaths SOURCE_DIR "${root}"
  SOURCES main.cpp $<TARGET_OBJECTS:Objects> $<IF:$<CONFIG:Debug>,${root}/debug.cpp,${root}/release.cpp>
  DEFINITIONS EXPECTED=$<IF:$<CONFIG:Debug>,1,2>)

# A target uses what is precompiled for it without an include, and gets it from a dependency of a
# dependency as well.
put(own.h "#pragma once" "struct Own {}\;")
put(shared.h "#pragma once" "struct Shared {}\;")
put(api.h "#pragma once")
put(precompiled.cpp "std::string text(Own, Shared) { return {}\; }")
cpp_library(TARGET Precompiled ${dirs} SOURCES PUBLIC api.h PRIVATE precompiled.cpp
  PRECOMPILE_HEADERS WINDOWS <string> DEFAULT <string> PRIVATE own.h
    PUBLIC <vector> "${root}/shared.h")
get_property(headers TARGET Precompiled PROPERTY INTERFACE_PRECOMPILE_HEADERS)
if(NOT headers STREQUAL "$<BUILD_INTERFACE:<vector$<ANGLE-R>>;$<BUILD_INTERFACE:${root}/shared.h>")
  message(FATAL_ERROR "An installed package would name this machine's file: ${headers}")
endif()
put(middle.cpp "std::vector<Shared> shared() { return {}\; }")
cpp_library(TARGET Middle ${dirs} SOURCES PRIVATE middle.cpp DEPENDENCIES PUBLIC Precompiled)
put(indirect.cpp "int main() { Shared shared\; (void)shared\; }")
cpp_binary(TARGET Indirect SOURCE_DIR "${root}" SOURCES indirect.cpp DEPENDENCIES Middle)

# One target can use the precompiled header of another, also one that no rule made.
put(first.cpp "std::string first() { return {}\; }")
put(second.cpp "std::string second() { return {}\; }")
put(third.cpp "std::string third() { return {}\; }")
cpp_library(TARGET First ${dirs} SOURCES PRIVATE first.cpp PRECOMPILE_HEADERS <string>)
cpp_library(TARGET Second ${dirs} SOURCES PRIVATE second.cpp
  PROPERTIES PRECOMPILE_HEADERS_REUSE_FROM First)
cpp_library(TARGET Third ${dirs} SOURCES PRIVATE third.cpp)
set_property(TARGET Third PROPERTY PRECOMPILE_HEADERS_REUSE_FROM First)

# enable_testing() counts wherever it is in the directory.
cpp_test(TARGET Early FRAMEWORK none SOURCE_DIR "${root}" SOURCES indirect.cpp DEPENDENCIES Middle)
if(NOT forgotten)
  enable_testing()
endif()
