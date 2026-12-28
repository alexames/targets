project(solo LANGUAGES CXX)
add_library(solo STATIC "${CMAKE_SOURCE_DIR}/solo.cpp")
add_library(solo::solo ALIAS solo)
target_include_directories(solo PUBLIC "$<BUILD_INTERFACE:${CMAKE_SOURCE_DIR}/include>"
  $<INSTALL_INTERFACE:include>)
install(TARGETS solo EXPORT soloConfig ARCHIVE DESTINATION lib)
install(EXPORT soloConfig NAMESPACE solo:: DESTINATION lib/cmake/solo)
install(FILES "${CMAKE_SOURCE_DIR}/include/solo.h" DESTINATION include)
