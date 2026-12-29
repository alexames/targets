# The project around this one has brought the target, with a call for the same package.
project(Called VERSION 1.0 LANGUAGES CXX)
targets_configure(DEPENDENCIES "bundle CONFIG")
cpp_library(TARGET Called ${places} SOURCES PUBLIC Called.h PRIVATE Called.cpp DEPENDENCIES PUBLIC pieces::large)
targets_package(NAME Called LIBRARIES Called DEPENDENCIES "pieces CONFIG")
