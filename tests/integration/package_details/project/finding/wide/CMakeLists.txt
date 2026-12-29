# A directory without rules, which finds another component than the project
find_package(format CONFIG REQUIRED COMPONENTS wide)
add_library(Wide STATIC "${CMAKE_SOURCE_DIR}/Wide.cpp")
target_include_directories(Wide PUBLIC "${CMAKE_SOURCE_DIR}/include")
target_link_libraries(Wide PUBLIC format::wide)
install(FILES "${CMAKE_SOURCE_DIR}/include/Wide.h" DESTINATION include COMPONENT Development)
