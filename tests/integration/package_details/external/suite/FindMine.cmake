if(NOT TARGET Mine::mine)
  add_library(Mine::mine INTERFACE IMPORTED)
endif()
set(Mine_FOUND TRUE)
