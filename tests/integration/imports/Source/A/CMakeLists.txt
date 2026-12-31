cpp_library(TARGET First INTERFACE DEFINITIONS PUBLIC HAS_FIRST)
# By now, First exists, so reading the directories in this order finds nothing wrong.
cpp_library(TARGET Second INTERFACE DEPENDENCIES PUBLIC Imports::B::Inner::Middle First)
