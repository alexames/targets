# The configuration files of packages write a folder like this. Only this directory has the library.
add_library(Foreign INTERFACE IMPORTED)
set_target_properties(Foreign PROPERTIES
  INTERFACE_INCLUDE_DIRECTORIES "${CMAKE_CURRENT_SOURCE_DIR}/../shared/foreign")
cpp_library(TARGET Shared SHARED
  SOURCES PRIVATE shared.cpp "${PROJECT_BINARY_DIR}/generated/generated.h"
  INCLUDES PRIVATE "${PROJECT_BINARY_DIR}/generated"
  DEPENDENCIES PRIVATE Foreign
  WINDOWS_EXPORT_ALL_SYMBOLS)
