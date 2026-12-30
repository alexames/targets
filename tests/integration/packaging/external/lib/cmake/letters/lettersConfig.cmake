if(NOT TARGET letters::letters)
  add_library(letters::letters INTERFACE IMPORTED)
  set_property(TARGET letters::letters PROPERTY INTERFACE_INCLUDE_DIRECTORIES
    "${CMAKE_CURRENT_LIST_DIR}/../../../include")
endif()
