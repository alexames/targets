math(EXPR last "${CMAKE_ARGC}-1")
file(WRITE "${CMAKE_ARGV${last}}/index.txt" "index")
file(WRITE "${CMAKE_ARGV${last}}/deep/page.txt" "page")
