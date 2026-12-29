# The package is described before what its programs need, and that is in another project.
project(Apps VERSION 1.0 LANGUAGES CXX)
targets_configure(${settings})
# Only this directory knows the program of the other package.
find_package(gadget CONFIG REQUIRED)
cpp_binary(TARGET Launcher SOURCES Launcher.cpp
  DATA $<TARGET_FILE:Neighbor> $<TARGET_FILE:Worker> $<TARGET_FILE:Later::Extension>
    $<TARGET_FILE:Records> $<TARGET_FILE:Gadget::gadget>)
set(scan "")
if(CMAKE_VERSION VERSION_GREATER_EQUAL 3.21)
  set(scan RUNTIME_DEPENDENCIES AUTO RUNTIME_SEARCH_DIRS folder)
endif()
targets_package(NAME Apps BINARIES Launcher ${scan})
cpp_binary(TARGET Neighbor SOURCES Neighbor.cpp DATA neighbor.txt)
target_link_libraries(Launcher PRIVATE Engine)
add_subdirectory(inner)
