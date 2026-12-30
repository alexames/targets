if(NOT TARGET numbers::numbers)
  add_library(numbers::numbers INTERFACE IMPORTED)
  set_property(TARGET numbers::numbers PROPERTY INTERFACE_INCLUDE_DIRECTORIES
    "${CMAKE_CURRENT_LIST_DIR}/../../../include")
endif()
