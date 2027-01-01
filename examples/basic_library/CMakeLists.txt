# Example: Basic Library
# Demonstrates cpp_library() usage

cmake_minimum_required(VERSION 3.25)
project(ExampleBasicLibrary VERSION 1.0.0)

# Include Targets
list(APPEND CMAKE_MODULE_PATH "${CMAKE_CURRENT_LIST_DIR}/../../cmake")
include(Targets)

# Define a simple library
cpp_library(
    TARGET MathLib
    SOURCES
        PUBLIC
            mathlib/calculator.h
        PRIVATE
            src/calculator.cpp
    HEADER_DIR include
    CXX_STANDARD 17
    VERSION ${PROJECT_VERSION}
    SOVERSION 1
)

message(STATUS "Example: basic_library - Created target MathLib")
