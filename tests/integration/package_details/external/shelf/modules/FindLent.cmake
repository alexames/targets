if(NOT TARGET Lent::lent)
  add_library(Lent::lent INTERFACE IMPORTED)
endif()
set(Lent_FOUND TRUE)
