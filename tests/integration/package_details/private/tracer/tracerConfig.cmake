if(NOT TARGET tracer::tracer)
  add_library(tracer::tracer INTERFACE IMPORTED)
  set_target_properties(tracer::tracer PROPERTIES INTERFACE_COMPILE_DEFINITIONS HAS_TRACER=1)
endif()
