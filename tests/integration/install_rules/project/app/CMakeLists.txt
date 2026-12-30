# Plugins can link the program.
cpp_binary(TARGET App EXPORT SuiteTargets
  SOURCES main.cpp
  DATA helper.sh "${CMAKE_BINARY_DIR}/vcpkg_installed/tools/ready.sh"
  DEPENDENCIES Suite::gear::Gear Lever::Lever
  PROPERTIES ENABLE_EXPORTS ON)
targets_resources(TARGET App FILES later.txt)

# INSTALL and EXPORT count from here on, just as install() does.
get_cmake_property(components COMPONENTS)
message(STATUS "COMPONENTS so far: ${components}")
install(CODE [[
  file(GLOB program "${CMAKE_INSTALL_PREFIX}/bin/App*")
  if(NOT program)
    message(FATAL_ERROR "The program is not installed so far.")
  endif()
]] COMPONENT Runtime)
