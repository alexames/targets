if(NOT TARGET Extra::sdk)
  add_library(Extra::sdk INTERFACE IMPORTED)
  set_target_properties(Extra::sdk PROPERTIES INTERFACE_COMPILE_DEFINITIONS HAS_EXTRA=1)
endif()
