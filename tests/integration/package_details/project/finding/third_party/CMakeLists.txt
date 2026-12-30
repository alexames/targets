# Every directory can link this target, but only this one has the variables of the package.
find_package(Pressed NAMES PRESSED CONFIG REQUIRED)
set_target_properties(Pressed::pressed PROPERTIES IMPORTED_GLOBAL TRUE)
find_package(core CONFIG REQUIRED)
