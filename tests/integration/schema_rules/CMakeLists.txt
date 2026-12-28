# Libraries from schemas and data, some of which other rules make. fake_compiler.py stands in for
# flatc and protoc, and understands as much of the schemas as this project needs. With -Dflatc=ON,
# -Dprotoc=ON or -Dgrpc=ON, the installed ones have to give the same results.
cmake_minimum_required(VERSION 3.20)
project(SchemaRules LANGUAGES CXX)
include("${repo}/cmake/Targets.cmake")
targets_configure(SOURCE_ROOT Source BINARY_ROOT Source HEADER_DIR . CXX_STANDARD 20
  POSITION_INDEPENDENT_CODE ON DEFINITIONS PROJECT_WIDE COPTS -DOPTION WARNINGS strict WERROR ON)
if(flatc)
  find_package(FlatBuffers NAMES flatbuffers FlatBuffers CONFIG REQUIRED)
  if(NOT TARGET flatbuffers::flatc)
    find_program(FLATBUFFERS_FLATC_EXECUTABLE flatc REQUIRED)
  endif()
else()
  set(FLATBUFFERS_FLATC_EXECUTABLE "${CMAKE_CURRENT_SOURCE_DIR}/fake_compiler.py")
endif()
if(protoc)
  set(CMAKE_FIND_PACKAGE_PREFER_CONFIG ON)
  find_package(Protobuf REQUIRED)
  if(grpc)
    find_package(gRPC REQUIRED)
  endif()
else()
  set(Protobuf_PROTOC_EXECUTABLE "${CMAKE_CURRENT_SOURCE_DIR}/fake_compiler.py")
  set(GRPC_CPP_PLUGIN_EXECUTABLE "${CMAKE_CURRENT_SOURCE_DIR}/fake_compiler.py")
endif()
# This is where FetchContent puts the sources of a library.
file(COPY fetched DESTINATION "${CMAKE_BINARY_DIR}/_deps")
add_subdirectory("${CMAKE_BINARY_DIR}/_deps/fetched" "${CMAKE_BINARY_DIR}/_deps/fetched-build")
if(NOT TARGET Fetched::fetched::FetchedProtos)
  message(SEND_ERROR "NAMESPACE_ROOT was ignored")
endif()
# The driver counts how often CMake runs.
file(APPEND "${CMAKE_BINARY_DIR}/configures" "x")
targets_import_all(Source)

# The settings of the project apply to these libraries, but its warnings do not.
cpp_library(TARGET Reference SOURCES PRIVATE reference.cpp WARNINGS default NO_WERROR)
foreach(library CommonSchemas CommonProtos GameSchemas LevelSchemas GameProtos Assets)
  foreach(property CXX_STANDARD CXX_EXTENSIONS CXX_SCAN_FOR_MODULES POSITION_INDEPENDENT_CODE
      INTERPROCEDURAL_OPTIMIZATION COMPILE_DEFINITIONS COMPILE_OPTIONS LINK_OPTIONS)
    get_property(value TARGET ${library} PROPERTY ${property})
    get_property(expected TARGET Reference PROPERTY ${property})
    if(NOT "${value}" STREQUAL "${expected}")
      message(SEND_ERROR "${property} of ${library} is '${value}', expected '${expected}'")
    endif()
  endforeach()
endforeach()
