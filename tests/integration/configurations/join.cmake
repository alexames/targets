# cmake -P join.cmake <file> <input>...
file(WRITE "${CMAKE_ARGV4}" "")
math(EXPR last "${CMAKE_ARGC} - 1")
foreach(index RANGE 5 ${last})
  file(READ "${CMAKE_ARGV${index}}" text)
  file(APPEND "${CMAKE_ARGV4}" "${text}")
endforeach()
