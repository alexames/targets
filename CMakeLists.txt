cmake_minimum_required(VERSION 3.20)

# Single source of truth for the version (also read by cmake/Targets.cmake). Included
# before project() so it can supply the VERSION below. See cmake/TargetsVersion.cmake.
include("${CMAKE_CURRENT_SOURCE_DIR}/cmake/TargetsVersion.cmake")

project(Targets
    VERSION ${TARGETS_VERSION}
    DESCRIPTION "Modern CMake build abstraction library"
    LANGUAGES NONE
)

# This CMakeLists.txt is for testing and building examples
# The library itself is header-only CMake modules

if(CMAKE_CURRENT_SOURCE_DIR STREQUAL CMAKE_SOURCE_DIR)
    set(_targets_top_level ON)
else()
    set(_targets_top_level OFF)
    list(APPEND CMAKE_MODULE_PATH "${CMAKE_CURRENT_SOURCE_DIR}/cmake")
    set(CMAKE_MODULE_PATH "${CMAKE_MODULE_PATH}" PARENT_SCOPE)
endif()

option(TARGETS_BUILD_EXAMPLES "Build example projects" ${_targets_top_level})
option(TARGETS_BUILD_TESTS "Build integration tests" ${_targets_top_level})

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

# Build examples
if(TARGETS_BUILD_EXAMPLES)
    add_subdirectory(examples)
endif()

# Build tests
if(TARGETS_BUILD_TESTS)
    enable_testing()
    add_subdirectory(tests)
endif()

install(DIRECTORY claude/skills DESTINATION share/targets/claude)
install(FILES docs/API.md docs/MIGRATION.md docs/CUSTOM_RULES.md DESTINATION share/targets/docs)
install(DIRECTORY tools/ DESTINATION share/targets/tools
  FILES_MATCHING PATTERN "*.py" PATTERN "test_*" EXCLUDE PATTERN "__pycache__" EXCLUDE)
