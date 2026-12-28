# Say where the tool runs and where it puts its temporary files.
cmake_minimum_required(VERSION 3.20)
file(TO_CMAKE_PATH "$ENV{TMPDIR}" temporary)
file(WRITE result.txt "${CMAKE_CURRENT_BINARY_DIR}\n${temporary}\n")
