# A project that writes the files of its package itself, in the place where Targets has its own
project(Own VERSION 1.0 LANGUAGES CXX)
add_library(odd::odd INTERFACE IMPORTED)
cpp_library(TARGET Own ${places} INSTALL SOURCES PUBLIC Own.h PRIVATE Own.cpp
  DEPENDENCIES PUBLIC odd::odd)
include(CMakePackageConfigHelpers)
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/config.in" "@PACKAGE_INIT@
add_library(odd::odd INTERFACE IMPORTED)
include(\"\${CMAKE_CURRENT_LIST_DIR}/OwnTargets.cmake\")\n")
configure_package_config_file("${CMAKE_CURRENT_BINARY_DIR}/config.in" OwnConfig.cmake
  INSTALL_DESTINATION lib/cmake/Own)
write_basic_package_version_file(OwnConfigVersion.cmake VERSION 7.7 COMPATIBILITY ExactVersion)
install(FILES "${CMAKE_CURRENT_BINARY_DIR}/OwnConfig.cmake"
  "${CMAKE_CURRENT_BINARY_DIR}/OwnConfigVersion.cmake" DESTINATION lib/cmake/Own COMPONENT Development)
