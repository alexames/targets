cpp_library(TARGET Mixer ${places} INSTALL SOURCES PUBLIC Mixer.h PRIVATE Mixer.cpp)
cpp_library(TARGET Effects ${places} INSTALL SOURCES PUBLIC Effects.h PRIVATE Effects.cpp
  PROPERTIES EXPORT_NAME effects)
