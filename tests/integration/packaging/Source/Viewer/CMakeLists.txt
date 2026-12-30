# Another program in the same folder of the package, with its own copy of glue in the build
cpp_binary(TARGET Viewer SOURCES main.cpp DEPENDENCIES glue::glue)
