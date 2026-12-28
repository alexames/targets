if(NOT TARGET Marks::marks)
  add_library(Marks::marks INTERFACE IMPORTED)
  set_property(TARGET Marks::marks PROPERTY INTERFACE_INCLUDE_DIRECTORIES
    "${CMAKE_CURRENT_LIST_DIR}/../../../include")
endif()
