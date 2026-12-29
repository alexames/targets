# A directory without rules, which finds another component than the project
find_package(format CONFIG REQUIRED COMPONENTS wide)
add_library(Wide STATIC "${CMAKE_SOURCE_DIR}/Wide.cpp")
target_include_directories(Wide PUBLIC "${CMAKE_SOURCE_DIR}/include")
target_link_libraries(Wide PUBLIC format::wide)
install(FILES "${CMAKE_SOURCE_DIR}/include/Wide.h" DESTINATION include COMPONENT Development)
# On Linux, the linker needs the shared libraries behind a shared library. The first of these is not
# one, and only this directory knows what kind of library the second one is.
find_package(Squeeze NAMES squeeze-ng CONFIG REQUIRED)
find_package(extra-sdk CONFIG REQUIRED)
add_library(Hiding SHARED "${CMAKE_SOURCE_DIR}/Hiding.cpp")
set_target_properties(Hiding PROPERTIES WINDOWS_EXPORT_ALL_SYMBOLS ON)
target_include_directories(Hiding PRIVATE "${CMAKE_SOURCE_DIR}/include")
target_link_libraries(Hiding PRIVATE Squeeze::squeeze Extra::sdk)
