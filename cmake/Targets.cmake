# Targets - Modern CMake Build Abstraction
# Version: see cmake/TargetsVersion.cmake (single source of truth)
# Homepage: https://github.com/alexames/targets
# License: MIT

if(TARGETS_INCLUDED)
    # A project around this one has loaded the rules, maybe from another copy.
    include("${CMAKE_CURRENT_LIST_DIR}/core/version_check.cmake")
    _targets_check_version()
    return()
endif()
set(TARGETS_INCLUDED TRUE)

# Every feature these modules use above this floor is version-guarded and degrades, so this
# is the whole compatibility statement. A CI job configures at exactly this version to keep
# that true.
if(CMAKE_VERSION VERSION_LESS "3.25")
    message(FATAL_ERROR "Targets requires CMake 3.25 or later")
endif()

# The functions below keep these, also in a project that asks for the behavior of an old CMake.
cmake_policy(SET CMP0054 NEW)
cmake_policy(SET CMP0057 NEW)
cmake_policy(SET CMP0069 NEW)

get_filename_component(TARGETS_CMAKE_DIR "${CMAKE_CURRENT_LIST_FILE}" PATH)

list(APPEND CMAKE_MODULE_PATH "${TARGETS_CMAKE_DIR}")

include("${TARGETS_CMAKE_DIR}/TargetsVersion.cmake")
include("${TARGETS_CMAKE_DIR}/TargetsBootstrap.cmake")
include("${TARGETS_CMAKE_DIR}/core/version_check.cmake")
get_cmake_property(_targets_loaded _targets_loaded)
_targets_check_version()
include("${TARGETS_CMAKE_DIR}/core/project.cmake")
include("${TARGETS_CMAKE_DIR}/core/resources.cmake")
include("${TARGETS_CMAKE_DIR}/core/package.cmake")
include("${TARGETS_CMAKE_DIR}/core/rules.cmake")
include("${TARGETS_CMAKE_DIR}/core/check_includes.cmake")
include("${TARGETS_CMAKE_DIR}/core/genrule.cmake")
include("${TARGETS_CMAKE_DIR}/core/install_export.cmake")
include("${TARGETS_CMAKE_DIR}/core/cpp_target.cmake")
include("${TARGETS_CMAKE_DIR}/core/cpp_library.cmake")
include("${TARGETS_CMAKE_DIR}/core/cpp_binary.cmake")
include("${TARGETS_CMAKE_DIR}/core/cpp_test.cmake")

include("${TARGETS_CMAKE_DIR}/dependencies/import_dependencies.cmake")
include("${TARGETS_CMAKE_DIR}/dependencies/find_targets.cmake")

include("${TARGETS_CMAKE_DIR}/codegen/flatbuffer_cpp_library.cmake")
include("${TARGETS_CMAKE_DIR}/codegen/protobuf_cpp_library.cmake")

include("${TARGETS_CMAKE_DIR}/utils/set_folder_for_targets.cmake")
include("${TARGETS_CMAKE_DIR}/utils/embed_binary.cmake")
include("${TARGETS_CMAKE_DIR}/utils/compiler_cache.cmake")

_targets_use_ide_folders()
if(NOT _targets_loaded)
    _targets_forget_former_compiler_cache()
endif()

message(STATUS "Targets: Modern CMake build abstraction loaded (version ${TARGETS_VERSION})")
include("${TARGETS_CMAKE_DIR}/utils/maintenance.cmake")
