if(NOT TARGET hidden::hidden)
  add_library(hidden::hidden INTERFACE IMPORTED)
  set_property(TARGET hidden::hidden PROPERTY INTERFACE_INCLUDE_DIRECTORIES
    "${CMAKE_CURRENT_LIST_DIR}/../../../include")
endif()
