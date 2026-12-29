# Another project, which has a package of its own
project(Motor VERSION 1.0 LANGUAGES CXX)
targets_configure(SOURCE_ROOT .)
cpp_library(TARGET Motor SHARED INSTALL EXPORT_HEADER VERSION 1.2 SOVERSION 1
  HEADER_DIR .. SOURCES PUBLIC motor/motor.h PRIVATE motor.cpp
  DEPENDENCIES PUBLIC Odd::odd)
export(EXPORT MotorTargets NAMESPACE Motor:: FILE "${CMAKE_BINARY_DIR}/exported/MotorTargets.cmake")
