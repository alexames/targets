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
  genrule(TARGET Folder ALL TOOL write.py OUTPUT_DIRECTORIES folder ARGUMENTS always folder/file.txt)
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
# If one of them changes, so do its results, and nothing else.
genrule(TARGET Again ALL TOOL cmake FOR_EACH Names OUTPUTS "again/<NAME>"
  ARGUMENTS -E copy <INPUT> <OUTPUT>)
embed_binary(TARGET EmbeddedAgain FILES Again)
file(GENERATE OUTPUT "${CMAKE_BINARY_DIR}/main-$<CONFIG>" CONTENT "$<TARGET_FILE:Main>")

# CMake would join some of these values with the next one.
genrule(TARGET Values ALL TOOL show.py OUTPUTS values.txt
  ARGUMENTS <OUTPUT> "s/[/(/" "a]" "C:\\folder\\" "cc -c $< -o x" "a > b" last
  ENVIRONMENT "FIRST=[\\" "ProgramFiles(x86)=C:/Program Files (x86)" "LAST=\$<" )

# Other arguments, another environment or another tool make other files.
genrule(TARGET Worded ALL TOOL show.py OUTPUTS worded.txt ARGUMENTS <OUTPUT> "${word}"
  ENVIRONMENT "FIRST=${word}")
set(tool ./tool.sh)
if(CMAKE_HOST_WIN32)
  set(tool ./tool.cmd)
endif()
genrule(TARGET ByPath ALL TOOL ${tool} OUTPUTS by_path.txt ARGUMENTS <OUTPUT>)

# CMake reads the regular expressions itself.
genrule(TARGET Filtered ALL TOOL show.py OUTPUTS filtered.txt
  ARGUMENTS <OUTPUT> "$<FILTER:a.cpp;a.h;b.h,INCLUDE,\\.h$>" "<$<FILTER:[a];b,EXCLUDE,[[]>>"
  ENVIRONMENT "FIRST=$<JOIN:$<FILTER:a.h;a.c,EXCLUDE,[.]h$>,+>" "LAST=$<1:[]>")

# find_library() makes such a target.
add_library(Unknown UNKNOWN IMPORTED)
set_target_properties(Unknown PROPERTIES IMPORTED_LOCATION "${CMAKE_CURRENT_SOURCE_DIR}/off")
genrule(TARGET FromLibrary ALL TOOL cmake INPUTS Unknown OUTPUTS from_library.txt
  ARGUMENTS -E copy <INPUT> <OUTPUT>)

# Inputs that only the build can name. It has to make them first.
cpp_library(TARGET Library SOURCES PRIVATE library.cpp)
cpp_library(TARGET Objects OBJECT SOURCES PRIVATE library.cpp)
add_custom_command(OUTPUT report.txt COMMAND "${CMAKE_COMMAND}" -E touch report.txt VERBATIM)
add_custom_target(Report DEPENDS report.txt)
set_property(TARGET Report PROPERTY REPORT "${CMAKE_CURRENT_BINARY_DIR}/report.txt")
genrule(TARGET FromBuild TOOL cmake OUTPUTS from_build.txt ARGUMENTS -E touch <OUTPUT>
  INPUTS $<TARGET_FILE:P::Library> $<TARGET_OBJECTS:Objects> $<TARGET_PROPERTY:Report,REPORT>)
# This one makes a file for the program whose sources it reads.
genrule(TARGET FromSources TOOL cmake INPUTS "$<TARGET_PROPERTY:Reading,SOURCES>"
  OUTPUTS from_sources.h ARGUMENTS -E touch <OUTPUT>)
cpp_binary(TARGET Reading SOURCES "${CMAKE_CURRENT_SOURCE_DIR}/main.cpp" DEPENDENCIES Embedded)
add_dependencies(Reading FromSources)
# The property names a file of a rule in another directory. Its target needs what this one makes.
genrule(TARGET FromProperty TOOL cmake INPUTS $<TARGET_PROPERTY:Described,DESCRIPTION>
  OUTPUTS from_property.h ARGUMENTS -E copy <INPUT> <OUTPUT>)
# A source can include any file of a rule.
genrule(TARGET Tokens TOOL write.py OUTPUTS tokens.tbl ARGUMENTS "1, 2, 3" <OUTPUT>)
cpp_library(TARGET Described SOURCES PRIVATE table.cpp FromProperty Tokens)
set_property(TARGET Described PROPERTY DESCRIPTION "${CMAKE_CURRENT_BINARY_DIR}/other/description.txt")
# There is no such target.
genrule(TARGET FromNobody ALL TOOL cmake INPUTS $<$<TARGET_EXISTS:Nobody>:$<TARGET_FILE:Nobody>>
  OUTPUTS from_nobody.txt ARGUMENTS -E touch <OUTPUT>)
targets_resources(TARGET Main FILES $<$<TARGET_EXISTS:Nobody>:$<TARGET_FILE:Nobody>>)

# A killed build leaves copies of its inputs behind.
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/_targets/run/0/bin/in/left.txt" "left")
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/in/right.txt" "right")
file(GLOB_RECURSE files "${CMAKE_CURRENT_BINARY_DIR}/right.txt" "${CMAKE_CURRENT_BINARY_DIR}/left.txt")
genrule(TARGET FromGlob ALL TOOL cmake INPUTS ${files} OUTPUTS from_glob.txt
  ARGUMENTS -E copy <INPUT> <OUTPUT>)

# The name of the input is one of this folder.
genrule(TARGET InFolder ALL TOOL cmake WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/other"
  INPUTS other/in.txt OUTPUTS in_folder.txt ARGUMENTS -E copy in.txt <OUTPUT>)

# A folder that can be empty, and a tool that finds its files itself
genrule(TARGET Pages TOOL split.py INPUTS pages.txt OUTPUT_DIRECTORIES pages
  ARGUMENTS <INPUT> <OUTPUT_DIRECTORY>)
genrule(TARGET Listed ALL TOOL list.py INPUTS Pages OUTPUTS listed.txt ARGUMENTS <INPUT> <OUTPUT>)
# The same folder by its path. A program gets it with its name.
targets_resources(TARGET Main DIRECTORIES "${CMAKE_CURRENT_BINARY_DIR}/pages/" DESTINATION read)
targets_resources(TARGET Main DIRECTORIES "$<1:${CMAKE_CURRENT_BINARY_DIR}/pages/>" DESTINATION again)
genrule(TARGET Found ALL LOCAL DEPFILE TOOL include.py INPUTS found.txt OUTPUTS found.txt
  ARGUMENTS <INPUT> <OUTPUT> <DEPFILE> ENVIRONMENT "LOG=${CMAKE_BINARY_DIR}/CMakeFiles")

# All configurations write to the second folder of the first rule, and to both files of the second.
genrule(TARGET Mixed ALL TOOL write.py OUTPUTS $<CONFIG>/mixed.txt OUTPUT_DIRECTORIES mixed
  ARGUMENTS $<CONFIG> <OUTPUT> <OUTPUT_DIRECTORY>/file.txt)
genrule(TARGET Shared ALL TOOL write.py OUTPUTS shared.txt OUTPUT_DIRECTORIES shared
  ARGUMENTS $<CONFIG> <OUTPUT> <OUTPUT_DIRECTORY>/file.txt)
