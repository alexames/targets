if(NOT TARGET format::format)
  add_library(format::format INTERFACE IMPORTED)
  set_target_properties(format::format PROPERTIES INTERFACE_COMPILE_DEFINITIONS HAS_FORMAT=1)
endif()
