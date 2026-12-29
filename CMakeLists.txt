cmake_minimum_required(VERSION 3.20)

# Single source of truth for the version (also read by cmake/Targets.cmake). Included
# before project() so it can supply the VERSION below. See cmake/TargetsVersion.cmake.
include("${CMAKE_CURRENT_SOURCE_DIR}/cmake/TargetsVersion.cmake")

project(Targets
    VERSION ${TARGETS_VERSION}
    DESCRIPTION "Modern CMake build abstraction library"
    LANGUAGES NONE
)

# The library consists of the modules in cmake/. This file builds the examples and tests, and
# installs the modules. A project that adds this directory to its own build gets none of that,
# and can load the rules with include(Targets).
set(top_level ON)
if(NOT CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR)
    set(top_level OFF)
    set(CMAKE_MODULE_PATH ${CMAKE_MODULE_PATH} "${CMAKE_CURRENT_SOURCE_DIR}/cmake" PARENT_SCOPE)
    get_cmake_property(loaded _targets_loaded)
    if(loaded OR TARGETS_INCLUDED)
        # The rules are there already, and include(Targets) can find those of the other copy first.
        include(cmake/core/version_check.cmake)
        _targets_check_version()
    endif()
endif()

option(TARGETS_BUILD_EXAMPLES "Build example projects" ${top_level})
option(TARGETS_BUILD_TESTS "Build integration tests" ${top_level})
option(TARGETS_INSTALL "Install the modules" ${top_level})

# Build examples
if(TARGETS_BUILD_EXAMPLES)
    add_subdirectory(examples)
endif()

# Build tests
if(TARGETS_BUILD_TESTS)
    enable_testing()
    add_subdirectory(tests)
endif()

if(NOT TARGETS_INSTALL)
    return()
endif()

# Install CMake modules
install(
    DIRECTORY cmake/
    DESTINATION share/targets/cmake
    FILES_MATCHING
        PATTERN "*.cmake"
        PATTERN "*.cpp"
)

# Install package config
include(CMakePackageConfigHelpers)
configure_package_config_file(
    "${CMAKE_CURRENT_SOURCE_DIR}/cmake/TargetsConfig.cmake.in"
    "${CMAKE_CURRENT_BINARY_DIR}/TargetsConfig.cmake"
    INSTALL_DESTINATION share/targets
)
# Before 1.0, a new minor version can break projects. It is found all the same: most of them build
# with it as they are, and the others get a message that names the call to change.
write_basic_package_version_file(
    "${CMAKE_CURRENT_BINARY_DIR}/TargetsConfigVersion.cmake"
    VERSION ${PROJECT_VERSION}
    COMPATIBILITY SameMajorVersion
)

install(
    FILES
        "${CMAKE_CURRENT_BINARY_DIR}/TargetsConfig.cmake"
        "${CMAKE_CURRENT_BINARY_DIR}/TargetsConfigVersion.cmake"
    DESTINATION share/targets
)

# Install the license alongside the package config so the copyright ships with the
# CMake install tree (the vcpkg port installs it separately via vcpkg_install_copyright).
install(
    FILES "${CMAKE_CURRENT_SOURCE_DIR}/LICENSE"
    DESTINATION share/targets
)

# The documentation links to the first two files. vcpkg prints the third after an installation.
install(FILES README.md CHANGELOG.md ports/targets/usage DESTINATION share/targets)
install(DIRECTORY docs skills DESTINATION share/targets)
install(DIRECTORY tools/ DESTINATION share/targets/tools
  FILES_MATCHING PATTERN "*.py" PATTERN "test_*" EXCLUDE PATTERN "__pycache__" EXCLUDE)
