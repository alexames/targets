# A package that only this directory has found, except for one of its targets
add_library(Found::Needed INTERFACE IMPORTED)
add_library(Found INTERFACE IMPORTED GLOBAL)
set_property(TARGET Found PROPERTY INTERFACE_LINK_LIBRARIES Found::Needed)
