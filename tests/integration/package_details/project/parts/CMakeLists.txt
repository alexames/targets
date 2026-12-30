# Programs in several components and folders, and what they need to start
project(Parts VERSION 1.0 LANGUAGES CXX)
targets_configure(DEPENDENCIES "glue CONFIG")
set(shared SHARED WINDOWS_EXPORT_ALL_SYMBOLS ${places})
cpp_library(TARGET Common ${shared} SOURCES PUBLIC Common.h PRIVATE Common.cpp
  DEPENDENCIES PRIVATE glue::glue)
# No program of the package needs this one.
cpp_library(TARGET Lonely ${shared} INSTALL SOURCES PUBLIC Lonely.h PRIVATE Lonely.cpp
  DEPENDENCIES PRIVATE glue::glue)
foreach(program Packer Player Closed)
  cpp_binary(TARGET ${program} SOURCES "${CMAKE_SOURCE_DIR}/main.cpp" DEPENDENCIES Common)
endforeach()
set(scan "")
if(CMAKE_VERSION VERSION_GREATER_EQUAL 3.21)
  set(scan RUNTIME_DEPENDENCIES AUTO)
endif()
targets_package(NAME Parts LIBRARIES Common)
targets_package(NAME Parts BINARIES Packer RUNTIME_COMPONENT Tools SYMBOLS_COMPONENT Symbols ${scan})
targets_package(NAME Parts BINARIES Player)
if(scan)
  # CMake compares the names of DLLs in lower case.
  targets_package(NAME Closed BINARIES INTO closed Closed ${scan}
    RUNTIME_EXCLUDE_REGEXES "/libglue" "Glue[.]DLL")
endif()
add_subdirectory(more)
