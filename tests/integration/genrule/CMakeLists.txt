# The ways to make files with genrule(), and the places that accept such a rule.
cmake_minimum_required(VERSION 3.20)
project(Generated LANGUAGES CXX)
include("${repo}/cmake/Targets.cmake")
targets_configure(SOURCE_ROOT . BINARY_ROOT . HEADER_DIR . CXX_STANDARD 17 CODEGEN_CACHE OFF
  TESTING)

# One run for each file. The names of the outputs follow those of the inputs.
genrule(TARGET Enums
  TOOL make_enum.py
  INPUTS prefix.txt
  FOR_EACH enums/color.txt enums/deep/shape.txt
  OUTPUTS <DIRECTORY>/<STEM>.h <DIRECTORY>/<STEM>.cpp
  ARGUMENTS <INPUT> "${CMAKE_CURRENT_SOURCE_DIR}/prefix.txt" <OUTPUTS>
  ENVIRONMENT "LOG=${log}")

# One run for all files, by a program of this project that prints what it writes.
cpp_binary(TARGET Join SOURCES join.cpp)
genrule(TARGET Joined ALL
  TOOL Generated::Join
  INPUTS prefix.txt Enums
  OUTPUTS "joined $<CONFIG>.txt"
  BYPRODUCTS count.txt
  ARGUMENTS "joined $<CONFIG>.txt" count.txt --file=<INPUTS>
  ENVIRONMENT "LOG=${log}")

# Files whose names only the tool knows.
genrule(TARGET Pages
  TOOL split.cmake
  INPUTS pages.txt
  OUTPUT_DIRECTORIES pages
  ARGUMENTS -Dpages=<INPUT> -D out=<OUTPUT_DIRECTORY> "-Dlog=${log}")

# A tool that finds its files itself, and says which.
genrule(TARGET Found LOCAL DEPFILE
  TOOL include.py
  INPUTS found.txt
  OUTPUTS found.txt
  ARGUMENTS <INPUT> <OUTPUT> <DEPFILE>
  ENVIRONMENT "LOG=${log}")

# What other rules make, by its path and by the rule. The second one is in another directory.
genrule(TARGET Copies ALL
  TOOL "${CMAKE_COMMAND}"
  FOR_EACH enums/color.h Generated::other::Other Found
  OUTPUTS copies/<DIRECTORY>/<NAME>
  ARGUMENTS -E copy <INPUT> <OUTPUT>)
genrule(TARGET Listed ALL TOOL list.py INPUTS Pages OUTPUTS listed.txt ARGUMENTS <OUTPUT> <INPUTS>)
genrule(TARGET ByPath ALL TOOL cmake INPUTS "${CMAKE_CURRENT_BINARY_DIR}/other/deep/other.txt"
  OUTPUTS "$<LOWER_CASE:By_Path>.txt" ARGUMENTS -E copy <INPUT> <OUTPUT>)

# A folder with one file that the rule names as well.
genrule(TARGET Both ALL TOOL cmake OUTPUT_DIRECTORIES both OUTPUTS both/a.txt
  ARGUMENTS -E touch <OUTPUT> <OUTPUT_DIRECTORY>/b.txt)

# Another result in each configuration, under the same name.
genrule(TARGET Configured ALL TOOL show.py OUTPUTS configured.txt OUTPUT_DIRECTORIES configured
  ARGUMENTS <OUTPUT> $<CONFIG> ENVIRONMENT "VALUE=<OUTPUT_DIRECTORY>/$<CONFIG>")

# A tool gets every value as the project wrote it.
set(NAME "another value")
genrule(TARGET Values ALL TOOL show.py OUTPUTS values.txt
  ARGUMENTS <OUTPUT> "" "a;b" "\\n" "\\d+" "\${NAME}" "C:\\Program Files" "two\nlines"
  ENVIRONMENT "VALUE=\\d\${NAME}")

# A tool for another system, which an emulator runs.
set(CMAKE_CROSSCOMPILING TRUE)
cpp_binary(TARGET Foreign SOURCES join.cpp)
set_property(TARGET Foreign PROPERTY CROSSCOMPILING_EMULATOR cmake -E env "LOG=${log}.emulated")
genrule(TARGET Emulated ALL TOOL Foreign INPUTS prefix.txt OUTPUTS emulated.txt BYPRODUCTS counted.txt
  ARGUMENTS <OUTPUT> counted.txt <INPUT>)
# A program of a package is one for this system, even if the toolchain names an emulator.
set(CMAKE_CROSSCOMPILING_EMULATOR no-such-emulator)
add_executable(Host::cmake IMPORTED)
set_property(TARGET Host::cmake PROPERTY IMPORTED_LOCATION "${CMAKE_COMMAND}")
genrule(TARGET Hosted ALL TOOL Host::cmake OUTPUTS hosted.txt ARGUMENTS -E touch <OUTPUT>)
set(CMAKE_CROSSCOMPILING FALSE)

# An object file.
cpp_library(TARGET Answers OBJECT SOURCES PRIVATE answer.cpp)
genrule(TARGET Answer TOOL cmake INPUTS $<TARGET_OBJECTS:Answers>
  OUTPUTS answer${CMAKE_CXX_OUTPUT_EXTENSION}
  ARGUMENTS -E copy $<TARGET_OBJECTS:Answers> <OUTPUT>)

# Generated headers and sources in a library, and generated files beside a program.
cpp_library(TARGET Names SOURCES PUBLIC Enums names.h PRIVATE names.cpp Answer)
cpp_binary(TARGET Main SOURCES main.cpp DEPENDENCIES Names DATA Pages Found Generated::other::Other)
file(GENERATE OUTPUT "${CMAKE_BINARY_DIR}/main-$<CONFIG>" CONTENT "$<TARGET_FILE:Main>")

# The files of a rule by their paths. That rule is in another directory.
cpp_binary(TARGET Paths SOURCES "${CMAKE_CURRENT_BINARY_DIR}/other/made.cpp"
  DATA "${CMAKE_CURRENT_BINARY_DIR}/other/deep/other.txt")
targets_package(NAME Generated BINARIES Main)

# A file that only a test needs.
genrule(TARGET Expected TOOL "${CMAKE_COMMAND}" OUTPUTS expected.txt ARGUMENTS -E touch <OUTPUT>)
targets_test(NAME "the expected file" COMMAND "${CMAKE_COMMAND}" -E compare_files
  "${CMAKE_CURRENT_BINARY_DIR}/expected.txt" "${CMAKE_CURRENT_BINARY_DIR}/other/deep/other.txt"
  DEPENDENCIES Expected)
