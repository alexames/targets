if(NOT TARGET Squeeze::squeeze)
  add_library(Squeeze::squeeze INTERFACE IMPORTED)
  set_target_properties(Squeeze::squeeze PROPERTIES INTERFACE_COMPILE_DEFINITIONS HAS_SQUEEZE=1)
endif()
