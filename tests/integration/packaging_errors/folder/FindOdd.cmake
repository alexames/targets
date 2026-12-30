set(Odd_FOUND TRUE)
if(NOT TARGET Odd::odd)
  add_library(Odd::odd INTERFACE IMPORTED)
endif()
