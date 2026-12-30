# Only this directory knows the program.
find_package(helper CONFIG REQUIRED)
targets_package(NAME Parts BINARIES INTO tools helper::helper)
