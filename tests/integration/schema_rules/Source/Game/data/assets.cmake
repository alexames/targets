# One file is here, and the other one beside the CMakeLists.txt. That one has no extension.
embed_binary(TARGET Assets FILES empty.txt MOTD AllBytes ~home.txt NAMESPACE game::assets)
# This rule shares a folder with others.
embed_binary(TARGET Shared FILES assets.cmake OUTPUT_DIR "${CMAKE_CURRENT_BINARY_DIR}/_shared")
file(CONFIGURE OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/_shared/stamp.h" CONTENT "#pragma once\n")
