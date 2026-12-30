cpp_library(TARGET Traits INTERFACE ${install}
  SOURCES PUBLIC traits/traits.h
  DEPENDENCIES PUBLIC Marks::marks)
if(mode STREQUAL "full")
  # The package is known here, since its declaration imports this directory.
  targets_package_files(PACKAGE Engine DESTINATION share/extra/notes FILES traits.txt)
endif()
