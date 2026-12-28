# Corner cases of genrule(): names and values that CMake treats specially, files that come and go,
# and files that another directory or another configuration makes. run.cmake writes the inputs.
cmake_minimum_required(VERSION 3.20)
project(P LANGUAGES CXX)  # CMake could take P::other::Tool for a path on drive P.
include("${repo}/cmake/Targets.cmake")
targets_configure(SOURCE_ROOT . BINARY_ROOT . HEADER_DIR . CXX_STANDARD 17)
if(cross)
  # Ninja has one command for all configurations here.
  genrule(TARGET Both ALL TOOL write.py OUTPUTS both.txt OUTPUT_DIRECTORIES both
    ARGUMENTS always both.txt both/file.txt)
  return()
endif()
add_subdirectory(other)

# Tools of another directory. If only the second target is built, that has to make the script first.
genrule(TARGET ByProgram ALL TOOL P::other::Tool OUTPUTS by_program.txt ARGUMENTS <OUTPUT>)
genrule(TARGET ByScript ALL TOOL "${CMAKE_CURRENT_BINARY_DIR}/other/made.py" OUTPUTS by_script.txt
  ARGUMENTS "a script" <OUTPUT>)

# The names of these files are false in a condition, or keywords of the rules that read them.
genrule(TARGET Names ALL TOOL cmake FOR_EACH 0 off N ./TOOL OUTPUTS "names/<NAME> <STEM>.txt"
  ARGUMENTS -E copy <INPUT> <OUTPUT>)
embed_binary(TARGET Embedded FILES 0 off N TOOL INPUTS ENVIRONMENT)
cpp_binary(TARGET Main SOURCES main.cpp DEPENDENCIES Embedded)
file(GENERATE OUTPUT "${CMAKE_BINARY_DIR}/main-$<CONFIG>" CONTENT "$<TARGET_FILE:Main>")

# CMake would join some of these values with the next one.
genrule(TARGET Values ALL TOOL show.py OUTPUTS values.txt
  ARGUMENTS <OUTPUT> "s/[/(/" "a]" "C:\\folder\\" "cc -c $< -o x" "a > b" last
  ENVIRONMENT "FIRST=[\\" "ProgramFiles(x86)=C:/Program Files (x86)" "LAST=\$<" )

# The name of the input is one of this folder.
genrule(TARGET InFolder ALL TOOL cmake WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/other"
  INPUTS other/in.txt OUTPUTS in_folder.txt ARGUMENTS -E copy in.txt <OUTPUT>)

# A folder that can be empty, and a tool that finds its files itself
genrule(TARGET Pages TOOL split.py INPUTS pages.txt OUTPUT_DIRECTORIES pages
  ARGUMENTS <INPUT> <OUTPUT_DIRECTORY>)
genrule(TARGET Listed ALL TOOL list.py INPUTS Pages OUTPUTS listed.txt ARGUMENTS <INPUT> <OUTPUT>)
genrule(TARGET Found ALL LOCAL DEPFILE TOOL include.py INPUTS found.txt OUTPUTS found.txt
  ARGUMENTS <INPUT> <OUTPUT> <DEPFILE> ENVIRONMENT "LOG=${CMAKE_BINARY_DIR}/log.txt")

# All configurations write to the second folder of the first rule, and to both files of the second.
genrule(TARGET Mixed ALL TOOL write.py OUTPUTS $<CONFIG>/mixed.txt OUTPUT_DIRECTORIES mixed
  ARGUMENTS $<CONFIG> <OUTPUT> <OUTPUT_DIRECTORY>/file.txt)
genrule(TARGET Shared ALL TOOL write.py OUTPUTS shared.txt OUTPUT_DIRECTORIES shared
  ARGUMENTS $<CONFIG> <OUTPUT> <OUTPUT_DIRECTORY>/file.txt)
