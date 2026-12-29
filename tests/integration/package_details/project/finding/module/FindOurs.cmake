if(NOT TARGET Ours::ours)
  add_library(Ours::ours INTERFACE IMPORTED)
endif()
set(Ours_FOUND TRUE)
