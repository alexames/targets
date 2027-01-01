# All have the same include directory.
foreach(name A B C)
  add_library(${name} STATIC ${name}/${name}.cpp)
  target_include_directories(${name} PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}")
endforeach()
target_link_libraries(B PUBLIC A)
target_link_libraries(C PUBLIC B)
# A test in the folder of a library does not own its headers.
add_executable(TestA A/test.cpp)
target_link_libraries(TestA PRIVATE A)
add_executable(TestCommon test.cpp)
target_include_directories(TestCommon PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
