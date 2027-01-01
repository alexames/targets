# Example: Code Generation with FlatBuffers
# Demonstrates flatbuffer_cpp_library(): a library from schemas, and a program that uses it.
#
# Requires FlatBuffers. Install it via vcpkg (vcpkg install flatbuffers), or on Ubuntu with
# apt install flatbuffers-compiler libflatbuffers-dev. The example returns early without it.

cmake_minimum_required(VERSION 3.25)
project(ExampleFlatBuffers VERSION 1.0.0 LANGUAGES CXX)

# Include Targets
list(APPEND CMAKE_MODULE_PATH "${CMAKE_CURRENT_LIST_DIR}/../../cmake")
include(Targets)

# Most packages are called flatbuffers and provide flatc. Ubuntu's is called FlatBuffers, and has
# its flatc in a package of its own.
find_package(FlatBuffers NAMES flatbuffers FlatBuffers CONFIG QUIET)
if(NOT TARGET flatbuffers::flatc)
    find_program(FLATBUFFERS_FLATC_EXECUTABLE flatc)
endif()
if(NOT FlatBuffers_FOUND OR NOT (TARGET flatbuffers::flatc OR FLATBUFFERS_FLATC_EXECUTABLE))
    message(STATUS "Example: codegen_flatbuffers - FlatBuffers not found; skipping")
    return()
endif()

# monster.fbs includes "game/item.fbs", a path below SCHEMA_ROOT_DIR, and so do C++ files that
# include "game/monster_generated.h".
flatbuffer_cpp_library(
    TARGET MonsterSchemas
    SCHEMAS
        schemas/game/item.fbs
        schemas/game/monster.fbs
    SCHEMA_ROOT_DIR schemas
)

cpp_binary(
    TARGET MonsterApp
    SOURCES
        src/main.cpp
    DEPENDENCIES
        MonsterSchemas
    CXX_STANDARD 17
)

message(STATUS "Example: codegen_flatbuffers - Created MonsterApp from schemas")
