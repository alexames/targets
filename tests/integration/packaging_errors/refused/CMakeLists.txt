# Another project of the same name
project(Refused LANGUAGES NONE)
targets_configure(SOURCE_ROOT . HEADER_DIR ..)
cpp_library(TARGET Other INSTALL SOURCES PUBLIC ../folder/core.h PRIVATE ../core.cpp)
