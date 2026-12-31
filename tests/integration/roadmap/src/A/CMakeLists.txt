file(WRITE "${PROJECT_BINARY_DIR}/include/first.h" "int first();\n")
file(WRITE "${PROJECT_BINARY_DIR}/include/secret.txt" "not public")
file(WRITE "${PROJECT_BINARY_DIR}/first.cpp" "int first(){return 42;}\n")
set(flags "")
if(exports)
  set(flags EXPORT BaseTargets)
endif()
# A header outside HEADER_DIR keeps every name that INCLUDES PUBLIC gives it.
file(WRITE "${PROJECT_BINARY_DIR}/extra/deep/extra.h" "#define EXTRA 1\n")
cpp_library(TARGET First HEADER_DIR "${PROJECT_BINARY_DIR}/include"
  SOURCES PUBLIC first.h "${PROJECT_BINARY_DIR}/extra/deep/extra.h"
    PRIVATE "${PROJECT_BINARY_DIR}/first.cpp"
  INCLUDES PUBLIC "${PROJECT_BINARY_DIR}/extra" "${PROJECT_BINARY_DIR}/extra/deep"
  COMPILE_FEATURES PUBLIC cxx_std_17 PRIVATE cxx_std_11 ${flags})
get_target_property(standard First CXX_STANDARD)
get_target_property(empty First TARGETS_HEADER_ONLY)
if(empty OR NOT standard EQUAL 17)
  message(FATAL_ERROR "Unexpected defaults")
endif()
# The second one looks like a path, but is none.
cpp_library(TARGET Traits INTERFACE DEFINITIONS PUBLIC TRAITS=1 ROUTE="/v1" ${flags})
