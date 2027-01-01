# Each library has an include directory of its own, and lists no header.
add_library(Core STATIC core/src/core.cpp)
target_include_directories(Core PUBLIC core/include PRIVATE core/src)

add_library(Mid STATIC mid/mid.cpp)
target_include_directories(Mid PUBLIC mid/include)
target_link_libraries(Mid PRIVATE Core)

add_library(Only INTERFACE)
target_include_directories(Only INTERFACE only)

# This one has a list.
add_library(Sets STATIC sets.cpp)
target_sources(Sets PUBLIC FILE_SET HEADERS BASE_DIRS . FILES sets.h PRIVATE sets_detail.h)
target_link_libraries(Sets PRIVATE Core Only)

add_executable(Program program.cpp)
target_link_libraries(Program PRIVATE Sets Mid)
