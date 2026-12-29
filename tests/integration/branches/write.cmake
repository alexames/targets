# cmake -P write.cmake <text> <file>...
math(EXPR last "${CMAKE_ARGC} - 1")
foreach(index RANGE 5 ${last})
  file(APPEND "${CMAKE_ARGV${index}}" "${CMAKE_ARGV4}")
endforeach()
