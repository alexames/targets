# Nothing lists this library. The programs that need it bring it along.
cpp_library(TARGET Secret SHARED WINDOWS_EXPORT_ALL_SYMBOLS SOURCES PUBLIC secret.h PRIVATE secret.cpp)
