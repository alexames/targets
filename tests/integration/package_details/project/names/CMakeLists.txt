# Libraries with an EXPORT_NAME, which had other names in the packages of older versions
project(Names VERSION 1.0 LANGUAGES CXX)
targets_configure(SOURCE_ROOT .)
add_subdirectory(core)
add_subdirectory(audio/mixer)
