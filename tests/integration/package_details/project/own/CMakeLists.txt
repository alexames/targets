# A project that writes the files of its package itself, in the place where Targets has its own
project(Own VERSION 1.0 LANGUAGES CXX)
include(CMakePackageConfigHelpers)
add_library(odd::odd INTERFACE IMPORTED)
# This looks almost like what version 0.15 of Targets left in the same place.
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/OwnConfig.cmake.in" "@PACKAGE_INIT@
include(CMakeFindDependencyMacro)
add_library(odd::odd INTERFACE IMPORTED)
include(\"\${CMAKE_CURRENT_LIST_DIR}/OwnTargets.cmake\")\n")
configure_package_config_file("${CMAKE_CURRENT_BINARY_DIR}/OwnConfig.cmake.in" OwnConfig.cmake
  INSTALL_DESTINATION lib/cmake/Own)
cpp_library(TARGET Own ${places} INSTALL SOURCES PUBLIC Own.h PRIVATE Own.cpp
  DEPENDENCIES PUBLIC odd::odd)
# Its config loads the libraries, which still get their labels and their include directories from here.
cpp_library(TARGET Inner ${places} INSTALL NAMESPACE_ROOT "${CMAKE_SOURCE_DIR}"
  SOURCES PUBLIC Inner.h PRIVATE Inner.cpp)
add_library(Native STATIC "${CMAKE_SOURCE_DIR}/Native.cpp")
target_include_directories(Native PUBLIC "${CMAKE_SOURCE_DIR}/include")
install(FILES "${CMAKE_SOURCE_DIR}/include/Native.h" DESTINATION include COMPONENT Development)
targets_package(NAME Own LIBRARIES Native)
write_basic_package_version_file(OwnConfigVersion.cmake VERSION 7.7 COMPATIBILITY ExactVersion)
install(FILES "${CMAKE_CURRENT_BINARY_DIR}/OwnConfig.cmake"
  "${CMAKE_CURRENT_BINARY_DIR}/OwnConfigVersion.cmake" DESTINATION lib/cmake/Own COMPONENT Development)
