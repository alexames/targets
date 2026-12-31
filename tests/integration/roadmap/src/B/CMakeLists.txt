set(flags "")
if(exports)
  set(flags EXPORT BaseTargets)
endif()
file(WRITE "${PROJECT_BINARY_DIR}/second.cpp" "int second(){return 2;}\n")
cpp_library(TARGET Second SHARED WINDOWS_EXPORT_ALL_SYMBOLS
  SOURCES PRIVATE "${PROJECT_BINARY_DIR}/second.cpp"
  DEPENDENCIES PUBLIC Demo::A::First Demo::A::Traits ${flags})
