if(NOT TARGET Gadget::gadget)
  add_executable(Gadget::gadget IMPORTED)
  set_target_properties(Gadget::gadget PROPERTIES IMPORTED_LOCATION
    "${CMAKE_CURRENT_LIST_DIR}/gadget.sh")
endif()
