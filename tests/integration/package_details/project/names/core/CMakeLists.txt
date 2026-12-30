cpp_library(TARGET Core ${places} INSTALL SOURCES PUBLIC Core.h PRIVATE Core.cpp)
cpp_library(TARGET CoreExtra ${places} INSTALL SOURCES PUBLIC CoreExtra.h PRIVATE CoreExtra.cpp
  PROPERTIES EXPORT_NAME Extra)
