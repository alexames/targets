# Only this directory sees what it finds.
add_library(Found::found INTERFACE IMPORTED)
cpp_library(TARGET Finder INTERFACE DEPENDENCIES PUBLIC Found::found)
