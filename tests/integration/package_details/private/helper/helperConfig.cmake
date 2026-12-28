if(NOT TARGET helper::helper)
  add_executable(helper::helper IMPORTED)
  set_target_properties(helper::helper PROPERTIES IMPORTED_LOCATION "${helper}")
endif()
