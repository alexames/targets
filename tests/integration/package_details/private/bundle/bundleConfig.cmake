# This package has the libraries of others in it.
if(NOT TARGET pieces::small)
  add_library(pieces::small INTERFACE IMPORTED)
endif()
