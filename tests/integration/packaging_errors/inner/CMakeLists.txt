# Only this directory knows the program of the other package.
add_executable(Other::tool IMPORTED)
set_target_properties(Other::tool PROPERTIES IMPORTED_LOCATION "${CMAKE_CURRENT_LIST_FILE}")
cpp_binary(TARGET Player SOURCES ../core.cpp DATA $<TARGET_FILE:Other::tool>)
