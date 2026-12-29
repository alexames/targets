if(NOT TARGET Vec::Vec)
  add_library(Vec::Vec INTERFACE IMPORTED)
  set_target_properties(Vec::Vec PROPERTIES INTERFACE_INCLUDE_DIRECTORIES
    "${CMAKE_CURRENT_LIST_DIR}/include")
endif()
