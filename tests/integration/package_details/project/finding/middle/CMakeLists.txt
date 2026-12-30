# An embedded project without rules, whose package is complete when the build no longer sees its targets
project(Middle VERSION 1.0 LANGUAGES CXX)
find_package(format CONFIG REQUIRED COMPONENTS wide)
find_package(Squeeze NAMES squeeze-ng CONFIG REQUIRED)
add_library(deps::small ALIAS Squeeze::squeeze)
add_library(Middle STATIC "${CMAKE_SOURCE_DIR}/Middle.cpp")
target_include_directories(Middle PUBLIC "${CMAKE_SOURCE_DIR}/include")
# The project around this one has found the last of these.
target_link_libraries(Middle PUBLIC format::wide deps::small format::core)
install(FILES "${CMAKE_SOURCE_DIR}/include/Middle.h" DESTINATION include COMPONENT Development)
targets_package(NAME Middle LIBRARIES Middle)
