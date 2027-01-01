cmake_minimum_required(VERSION 3.20)
project(Consumer LANGUAGES CXX)
find_package(Demo CONFIG REQUIRED)
if(exports AND NOT TARGET Demo::Third)
  message(FATAL_ERROR "Missing second export set")
endif()
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/client.cpp"
  "#include <first.h>\n#include <extra.h>\n#undef EXTRA\n#include <deep/extra.h>\n"
  "int main(){return first()!=42 || TRAITS!=1 || EXTRA!=1;}\n")
add_executable(client "${CMAKE_CURRENT_BINARY_DIR}/client.cpp")
target_link_libraries(client PRIVATE Demo::B::Second)
