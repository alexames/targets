project(solo LANGUAGES CXX)
# Others do not know the name of the target itself.
add_library(solo_static STATIC "${CMAKE_SOURCE_DIR}/solo.cpp")
add_library(solo::solo ALIAS solo_static)
set_target_properties(solo_static PROPERTIES EXPORT_NAME solo)
target_include_directories(solo_static PUBLIC "$<BUILD_INTERFACE:${CMAKE_SOURCE_DIR}/include>"
  $<INSTALL_INTERFACE:include>)
install(TARGETS solo_static EXPORT soloConfig ARCHIVE DESTINATION lib)
install(EXPORT soloConfig NAMESPACE solo:: DESTINATION lib/cmake/solo)
install(FILES "${CMAKE_SOURCE_DIR}/include/solo.h" DESTINATION include)
