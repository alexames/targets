# Libraries with an EXPORT_NAME, which keep the names that they have in the project as well
project(Names VERSION 1.0 LANGUAGES CXX)
targets_configure(SOURCE_ROOT .)
add_subdirectory(core)
add_subdirectory(audio/mixer)
