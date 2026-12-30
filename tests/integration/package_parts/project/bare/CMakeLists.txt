# A library whose headers no rule lists. The first package has no folder for headers, and in the
# second one a plain install() puts them there.
project(Bare VERSION 1.0 LANGUAGES CXX)
targets_configure(${settings})
cpp_library(TARGET Bare INSTALL SOURCES PRIVATE Bare.cpp INCLUDES PUBLIC .)
project(Loose VERSION 1.0 LANGUAGES CXX)
cpp_library(TARGET Loose INSTALL SOURCES PRIVATE Loose.cpp INCLUDES PUBLIC .)
install(FILES Loose.h DESTINATION include COMPONENT Loose)
