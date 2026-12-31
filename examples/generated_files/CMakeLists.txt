# Example: files that the build generates
# Demonstrates genrule(): a script turns each list of names into an enum with a function that
# returns the name of a value, and a library compiles the result.

cmake_minimum_required(VERSION 3.20)
project(GeneratedFilesExample VERSION 1.0.0 LANGUAGES CXX)

# Include Targets
list(APPEND CMAKE_MODULE_PATH "${CMAKE_CURRENT_LIST_DIR}/../../cmake")
include(Targets)

# Runs once for each list, and names the files after it: color.h, color.cpp, shape.h, shape.cpp.
genrule(
    TARGET Enums
    TOOL make_enum.py
    FOR_EACH
        color.txt
        shape.txt
    OUTPUTS
        <STEM>.h
        <STEM>.cpp
    ARGUMENTS
        <INPUT>
        <OUTPUTS>
)

# The rule stands for its files. The headers are public here, and the sources are compiled.
cpp_library(
    TARGET Names
    SOURCES
        PUBLIC
            Enums
    CXX_STANDARD 17
)

cpp_binary(
    TARGET NamesApp
    SOURCES
        src/main.cpp
    DEPENDENCIES
        Names
    CXX_STANDARD 17
)

message(STATUS "Example: generated_files - Created NamesApp from generated code")
