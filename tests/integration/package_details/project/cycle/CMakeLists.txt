# Two packages that need each other
project(Cycle VERSION 1.0 LANGUAGES CXX)
cpp_library(TARGET CycleW ${places} SOURCES PUBLIC CycleW.h)
cpp_library(TARGET CycleX ${places} SOURCES PUBLIC CycleX.h DEPENDENCIES PUBLIC CycleY)
cpp_library(TARGET CycleY ${places} SOURCES PUBLIC CycleY.h)
cpp_library(TARGET CycleZ ${places} SOURCES PUBLIC CycleZ.h DEPENDENCIES PUBLIC CycleW)
targets_package(NAME CycleOne LIBRARIES CycleW)
targets_package(NAME CycleTwo LIBRARIES CycleY CycleZ)
targets_package(NAME CycleOne LIBRARIES CycleX)
