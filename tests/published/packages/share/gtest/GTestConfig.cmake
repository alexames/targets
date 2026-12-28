# Stands in for Google Test, so that the examples build without a network connection. It has what
# they use, and what CMake needs to find the tests of a program.
if(NOT TARGET GTest::gtest)
  add_library(GTest::gtest INTERFACE IMPORTED)
  set_target_properties(GTest::gtest PROPERTIES
    INTERFACE_INCLUDE_DIRECTORIES "${CMAKE_CURRENT_LIST_DIR}/include")
  add_library(GTest::gtest_main INTERFACE IMPORTED)
  set_target_properties(GTest::gtest_main PROPERTIES
    INTERFACE_LINK_LIBRARIES GTest::gtest
    INTERFACE_SOURCES "${CMAKE_CURRENT_LIST_DIR}/gtest_main.cpp")
endif()
