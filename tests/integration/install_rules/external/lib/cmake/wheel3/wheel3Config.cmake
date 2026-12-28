# The target has no version in its name, unlike the package.
if(NOT TARGET wheel::wheel)
  add_library(wheel::wheel INTERFACE IMPORTED)
  set_property(TARGET wheel::wheel PROPERTY INTERFACE_INCLUDE_DIRECTORIES
    "${CMAKE_CURRENT_LIST_DIR}/include")
endif()
