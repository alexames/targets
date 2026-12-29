# A project with INSTALL on its rules, and with what can stand beside them: other projects, native
# install commands, targets that change later, and targets_package() calls for the same package. It
# asks for less than the rules need, which makes CMake choose the behavior of old versions.
cmake_minimum_required(VERSION 3.10)
project(Suite VERSION 2.1 LANGUAGES CXX)
include("${repo}/cmake/Targets.cmake")
# The build directory lies below HEADER_DIR, and so do generated headers.
targets_configure(SOURCE_ROOT . HEADER_DIR "${CMAKE_CURRENT_SOURCE_DIR}" CXX_STANDARD 17)

# This waits for the first rule that puts something into the package.
targets_package_files(PACKAGE Suite DESTINATION share/notes FILES notes.txt)

add_library(Odd::odd INTERFACE IMPORTED GLOBAL)  # No package has it.
add_subdirectory(motor)
add_subdirectory(lever EXCLUDE_FROM_ALL)
add_subdirectory(gear)
add_subdirectory(plain)
add_subdirectory(app)
add_subdirectory(tools)
add_subdirectory(plug)

# The targets that programs, scripts and licenses come from. Nothing else needs them.
genrule(TARGET NoticeText TOOL cmake INPUTS notes.txt OUTPUTS NOTICES
  ARGUMENTS -E copy <INPUT> <OUTPUT>)
genrule(TARGET Table TOOL cmake INPUTS notes.txt OUTPUTS table.txt
  ARGUMENTS -E copy <INPUT> <OUTPUT>)
genrule(TARGET Helpers TOOL make_helpers.cmake OUTPUT_DIRECTORIES helpers
  ARGUMENTS <OUTPUT_DIRECTORY>)
add_custom_target(docs)  # A folder has the same name.

targets_package(NAME Suite BINARIES INTO extra Suite::app::App DEPENDENCIES "letters CONFIG")
targets_package(NAME Suite
  BINARIES INTO plugins Suite::plug::Plug
  FILES "${CMAKE_CURRENT_BINARY_DIR}/table.txt"
  DIRECTORIES docs scripts
  PROGRAMS Helpers
  EXCLUDE drafts/
  LICENSE NoticeText
  ARCHIVES ZIP)
targets_package(NAME "Suite Manual" DIRECTORIES docs EXCLUDE drafts)
