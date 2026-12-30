# An embedded project, which asks for the package that the one around it has found before
project(Inside VERSION 1.0 LANGUAGES CXX)
targets_configure(DEPENDENCIES "format 2.1 CONFIG COMPONENTS core")
cpp_library(TARGET Inside ${places} INSTALL SOURCES PUBLIC Inside.h PRIVATE Inside.cpp
  DEPENDENCIES PUBLIC format::core)
