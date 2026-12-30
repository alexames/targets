# This package has the libraries of others in it. As the files that install(EXPORT) writes, it does not load
# beside a part of them.
if(TARGET pieces::small AND NOT TARGET pieces::extra)
  message(FATAL_ERROR "Some of the targets of bundle are there already.")
elseif(NOT TARGET pieces::small)
  foreach(piece small large extra)
    add_library(pieces::${piece} INTERFACE IMPORTED)
  endforeach()
endif()
set(bundle_small_FOUND TRUE)
