# Example: a package with a library, a program and data
# Demonstrates targets_package(): one call describes what `cmake --install` puts into a folder
# and what `cpack` puts into an archive.

cmake_minimum_required(VERSION 3.20)
project(PackagingExample VERSION 1.0.0 LANGUAGES CXX)

# Include Targets
list(APPEND CMAKE_MODULE_PATH "${CMAKE_CURRENT_LIST_DIR}/../../cmake")
include(Targets)

targets_configure(SOURCE_ROOT Source HEADER_DIR . CXX_STANDARD 17)

# The labels import the directories below Source. Other projects can use the library as
# Hello::Welcome::Welcome after find_package(Hello 1.0 CONFIG REQUIRED).
targets_package(
    NAME Hello
    LIBRARIES
        PackagingExample::Welcome::Welcome
    BINARIES
        PackagingExample::App::HelloApp
    DIRECTORIES
        Phrases
    EXCLUDE
        "*.draft"
    README README.md
    ARCHIVES
        ZIP
)

message(STATUS "Example: packaging - Created the package Hello")
