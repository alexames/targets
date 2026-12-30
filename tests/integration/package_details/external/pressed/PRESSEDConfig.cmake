if(NOT TARGET Pressed::pressed)
  add_library(Pressed::pressed INTERFACE IMPORTED)
  set_target_properties(Pressed::pressed PROPERTIES INTERFACE_COMPILE_DEFINITIONS HAS_PRESSED=1)
endif()
