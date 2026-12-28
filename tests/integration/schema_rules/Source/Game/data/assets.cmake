# One file is here, and the other one beside the CMakeLists.txt. That one has no extension.
embed_binary(TARGET Assets FILES empty.txt MOTD AllBytes ~home.txt NAMESPACE game::assets)
