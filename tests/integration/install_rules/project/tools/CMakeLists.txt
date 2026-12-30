# These settings count for the rules of this directory only.
set(CMAKE_INSTALL_BINDIR libexec)
set(CMAKE_INSTALL_DEFAULT_COMPONENT_NAME Tools)
cpp_binary(TARGET Tool INSTALL SOURCES tool.cpp)
