cpp_binary(TARGET Packer SOURCES main.cpp
  DEPENDENCIES Engine::Math::Math Engine::Secret::Secret glue::glue)
# The package needs it all the same.
set_property(TARGET Packer PROPERTY EXCLUDE_FROM_ALL ON)
